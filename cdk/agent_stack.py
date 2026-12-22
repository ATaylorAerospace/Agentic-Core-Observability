# Agentic Core Observability - CDK Infrastructure Stack
# Copyright (c) 2026 A Taylor. All rights reserved.
# Licensed under the MIT License.
#
# Provisions the Amazon Bedrock AgentCore resources the platform runs on:
#   - AgentCore Runtime: hosts the Strands Supervisor, Researcher and Analyst
#     (container image built from ../Dockerfile and pushed to ECR)
#   - AgentCore Memory: long-term facts and user preferences per user
#   - IAM execution role scoped to exactly what the agent calls
# Code Interpreter and Web Search are AWS-managed AgentCore tools, so they need
# permissions but no resources.
#
# This replaces the earlier Bedrock Agents (AWS::Bedrock::Agent), which AWS put
# in maintenance mode on 2026-06-30 in favour of AgentCore.

from __future__ import annotations

import os
from pathlib import Path

from aws_cdk import CfnOutput, Stack, Tags
from aws_cdk import aws_bedrockagentcore as agentcore
from aws_cdk import aws_ecr_assets as ecr_assets
from aws_cdk import aws_iam as iam
from constructs import Construct

REPO_ROOT = Path(__file__).resolve().parent.parent

# Bedrock cross-region inference profile used by every agent.
# Override with BEDROCK_MODEL_ID at synth time.
FOUNDATION_MODEL_ID = os.environ.get("BEDROCK_MODEL_ID", "us.anthropic.claude-sonnet-5-6")

RUNTIME_NAME = "agentic_core_observability"
MEMORY_NAME = "agentic_core_observability_memory"
MEMORY_EVENT_EXPIRY_DAYS = 90
# Must match FACTS_NAMESPACE / PREFERENCES_NAMESPACE in src/agents/memory.py.
FACTS_NAMESPACE = "/facts/{actorId}"
PREFERENCES_NAMESPACE = "/preferences/{actorId}"


class AgenticCoreObservabilityStack(Stack):
    """CloudFormation stack for the Agentic Core Observability platform."""

    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # ------------------------------------------------------------------
        # AgentCore Memory - long-term facts and preferences per user
        # ------------------------------------------------------------------
        memory = agentcore.CfnMemory(
            self,
            "AgentMemory",
            name=MEMORY_NAME,
            description="Long-term memory for Agentic Core Observability",
            event_expiry_duration=MEMORY_EVENT_EXPIRY_DAYS,
            memory_strategies=[
                agentcore.CfnMemory.MemoryStrategyProperty(
                    semantic_memory_strategy=agentcore.CfnMemory.SemanticMemoryStrategyProperty(
                        name="facts",
                        description="Facts learned from conversations",
                        namespaces=[FACTS_NAMESPACE],
                    )
                ),
                agentcore.CfnMemory.MemoryStrategyProperty(
                    user_preference_memory_strategy=agentcore.CfnMemory.UserPreferenceMemoryStrategyProperty(
                        name="preferences",
                        description="Report format, sources and analysis depth preferences",
                        namespaces=[PREFERENCES_NAMESPACE],
                    )
                ),
            ],
        )

        # ------------------------------------------------------------------
        # Container image (ARM64, required by AgentCore Runtime)
        # ------------------------------------------------------------------
        image = ecr_assets.DockerImageAsset(
            self,
            "AgentImage",
            directory=str(REPO_ROOT),
            platform=ecr_assets.Platform.LINUX_ARM64,
        )

        # ------------------------------------------------------------------
        # Runtime execution role (per the AgentCore Runtime permissions guide)
        # ------------------------------------------------------------------
        region, account = self.region, self.account
        runtime_role = iam.Role(
            self,
            "RuntimeRole",
            description="Execution role for the Agentic Core Observability AgentCore Runtime",
            # Only AgentCore acting for this account and Region may assume it
            # (prevents the confused-deputy problem).
            assumed_by=iam.ServicePrincipal(
                "bedrock-agentcore.amazonaws.com",
                conditions={
                    "StringEquals": {"aws:SourceAccount": account},
                    "ArnLike": {"aws:SourceArn": f"arn:aws:bedrock-agentcore:{region}:{account}:*"},
                },
            ),
        )
        image.repository.grant_pull(runtime_role)

        runtime_log_groups = f"arn:aws:logs:{region}:{account}:log-group:/aws/bedrock-agentcore/runtimes/*"
        statements = [
            iam.PolicyStatement(
                sid="RuntimeLogs",
                actions=["logs:CreateLogGroup", "logs:DescribeLogStreams"],
                resources=[runtime_log_groups],
            ),
            iam.PolicyStatement(
                sid="RuntimeLogStreams",
                actions=["logs:CreateLogStream", "logs:PutLogEvents"],
                resources=[f"{runtime_log_groups}:log-stream:*"],
            ),
            iam.PolicyStatement(
                sid="DescribeLogGroups",
                actions=["logs:DescribeLogGroups"],
                resources=[f"arn:aws:logs:{region}:{account}:log-group:*"],
            ),
            iam.PolicyStatement(
                sid="Tracing",
                actions=[
                    "xray:PutTraceSegments",
                    "xray:PutTelemetryRecords",
                    "xray:GetSamplingRules",
                    "xray:GetSamplingTargets",
                ],
                resources=["*"],
            ),
            iam.PolicyStatement(
                sid="Metrics",
                actions=["cloudwatch:PutMetricData"],
                resources=["*"],
                conditions={"StringEquals": {"cloudwatch:namespace": "bedrock-agentcore"}},
            ),
            iam.PolicyStatement(
                sid="WorkloadIdentity",
                actions=[
                    "bedrock-agentcore:GetWorkloadAccessToken",
                    "bedrock-agentcore:GetWorkloadAccessTokenForJWT",
                ],
                resources=[
                    f"arn:aws:bedrock-agentcore:{region}:{account}:workload-identity-directory/default",
                    f"arn:aws:bedrock-agentcore:{region}:{account}:workload-identity-directory/default/workload-identity/{RUNTIME_NAME}-*",
                ],
            ),
            iam.PolicyStatement(
                sid="ModelInvocation",
                actions=["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"],
                resources=[
                    "arn:aws:bedrock:*::foundation-model/*",
                    f"arn:aws:bedrock:*:{account}:inference-profile/*",
                ],
            ),
            iam.PolicyStatement(
                sid="Memory",
                actions=[
                    "bedrock-agentcore:CreateEvent",
                    "bedrock-agentcore:ListEvents",
                    "bedrock-agentcore:RetrieveMemoryRecords",
                ],
                resources=[memory.attr_memory_arn],
            ),
            iam.PolicyStatement(
                sid="CodeInterpreter",
                actions=[
                    "bedrock-agentcore:StartCodeInterpreterSession",
                    "bedrock-agentcore:InvokeCodeInterpreter",
                    "bedrock-agentcore:StopCodeInterpreterSession",
                ],
                resources=[
                    # AWS-managed interpreter (account field is the literal "aws")
                    f"arn:aws:bedrock-agentcore:{region}:aws:code-interpreter/*",
                    f"arn:aws:bedrock-agentcore:{region}:{account}:code-interpreter/*",
                ],
            ),
            iam.PolicyStatement(
                sid="WebSearch",
                actions=["bedrock-agentcore:InvokeWebSearch"],
                resources=[f"arn:aws:bedrock-agentcore:{region}:aws:tool/web-search.v1"],
            ),
        ]
        for statement in statements:
            runtime_role.add_to_policy(statement)

        # ------------------------------------------------------------------
        # AgentCore Runtime - hosts the Strands agents
        # ------------------------------------------------------------------
        runtime = agentcore.CfnRuntime(
            self,
            "AgentRuntime",
            agent_runtime_name=RUNTIME_NAME,
            description="Strands Supervisor, Researcher and Analyst with loop detection",
            role_arn=runtime_role.role_arn,
            agent_runtime_artifact=agentcore.CfnRuntime.AgentRuntimeArtifactProperty(
                container_configuration=agentcore.CfnRuntime.ContainerConfigurationProperty(
                    container_uri=image.image_uri,
                ),
            ),
            network_configuration=agentcore.CfnRuntime.NetworkConfigurationProperty(
                network_mode="PUBLIC",
            ),
            protocol_configuration="HTTP",
            environment_variables={
                "BEDROCK_MODEL_ID": FOUNDATION_MODEL_ID,
                "AGENTCORE_MEMORY_ID": memory.attr_memory_id,
                "LOG_LEVEL": "INFO",
            },
        )
        # The role's policy must exist before the runtime first pulls the image.
        runtime.node.add_dependency(runtime_role)

        CfnOutput(self, "AgentRuntimeArn", value=runtime.attr_agent_runtime_arn,
                  description="Invoke with bedrock-agentcore InvokeAgentRuntime")
        CfnOutput(self, "AgentRuntimeId", value=runtime.attr_agent_runtime_id)
        CfnOutput(self, "MemoryId", value=memory.attr_memory_id,
                  description="Set as AGENTCORE_MEMORY_ID to use memory locally")

        self.memory = memory
        self.image = image
        self.runtime_role = runtime_role
        self.runtime = runtime

        # ------------------------------------------------------------------
        # Tags
        # ------------------------------------------------------------------
        Tags.of(self).add("project", "agentic-core-observability")
        Tags.of(self).add("managed-by", "aws-cdk")
        Tags.of(self).add("author", "a-taylor")
