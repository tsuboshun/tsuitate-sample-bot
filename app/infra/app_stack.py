from pathlib import Path

from aws_cdk import (
    ArnFormat,
    CfnOutput,
    CfnParameter,
    Duration,
    Fn,
    RemovalPolicy,
    Stack,
)
from aws_cdk import aws_cloudfront as cloudfront
from aws_cdk import aws_cloudfront_origins as origins
from aws_cdk import aws_dynamodb as dynamodb
from aws_cdk import aws_iam as iam
from aws_cdk import aws_lambda as lambda_
from aws_cdk import aws_logs as logs
from constructs import Construct


class AppStack(Stack):

    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        app_dir = Path(__file__).resolve().parents[1]
        project_dir = Path(__file__).resolve().parents[2]

        webhook_secret = CfnParameter(
            self,
            "WebhookSecret",
            type="String",
            no_echo=True,
            min_length=1,
            description="Secret returned by registerBot. Used to verify Tsuitate bot webhook HMAC signatures.",
        )
        reserved_concurrency = CfnParameter(
            self,
            "ReservedConcurrency",
            type="Number",
            default=2,
            min_value=0,
            description="Maximum concurrent Lambda executions. Set to 0 to stop the bot in an emergency.",
        )
        webhook_path = CfnParameter(
            self,
            "WebhookPath",
            type="String",
            default="/webhook/0000000000000000",
            allowed_pattern=r"^/[A-Za-z0-9/_-]{16,160}$",
            description="Random webhook path to register. Use a value separate from WebhookSecret.",
        )

        bindings_layer = lambda_.LayerVersion(
            self,
            "TsuitateBindingsLayer",
            code=lambda_.Code.from_asset(str(project_dir / "target" / "wheels")),
            compatible_architectures=[lambda_.Architecture.ARM_64],
            compatible_runtimes=[lambda_.Runtime.PYTHON_3_12],
            description="Built tsuitate_bindings wheel for the bot Lambda.",
        )

        bot_log_group = logs.LogGroup(
            self,
            "RandomLegalMoveBotLogGroup",
            removal_policy=RemovalPolicy.DESTROY,
        )
        game_state_table = dynamodb.Table(
            self,
            "BotGameStateTable",
            partition_key=dynamodb.Attribute(
                name="botGameId",
                type=dynamodb.AttributeType.STRING,
            ),
            sort_key=dynamodb.Attribute(
                name="seat",
                type=dynamodb.AttributeType.STRING,
            ),
            billing_mode=dynamodb.BillingMode.PROVISIONED,
            read_capacity=25,
            write_capacity=25,
            time_to_live_attribute="expiresAt",
            removal_policy=RemovalPolicy.DESTROY,
        )
        bot_function = lambda_.Function(
            self,
            "RandomLegalMoveBot",
            runtime=lambda_.Runtime.PYTHON_3_12,
            architecture=lambda_.Architecture.ARM_64,
            handler="handler.lambda_handler",
            code=lambda_.Code.from_asset(str(app_dir / "lambda_bot")),
            timeout=Duration.seconds(10),
            memory_size=256,
            reserved_concurrent_executions=reserved_concurrency.value_as_number,
            layers=[bindings_layer],
            log_group=bot_log_group,
            environment={
                "WEBHOOK_SECRET": webhook_secret.value_as_string,
                "GAME_STATE_TABLE_NAME": game_state_table.table_name,
                "GAME_STATE_TTL_SECONDS": "86400",
            },
        )
        game_state_table.grant_read_write_data(bot_function)

        function_url = bot_function.add_function_url(
            auth_type=lambda_.FunctionUrlAuthType.AWS_IAM,
        )
        origin_access_control = cloudfront.CfnOriginAccessControl(
            self,
            "BotFunctionUrlOriginAccessControl",
            origin_access_control_config=cloudfront.CfnOriginAccessControl.OriginAccessControlConfigProperty(
                name="BotFunctionUrlOriginAccessControl",
                origin_access_control_origin_type="lambda",
                signing_behavior="always",
                signing_protocol="sigv4",
            ),
        )

        distribution = cloudfront.Distribution(
            self,
            "BotDistribution",
            default_behavior=cloudfront.BehaviorOptions(
                origin=origins.FunctionUrlOrigin(function_url),
                allowed_methods=cloudfront.AllowedMethods.ALLOW_ALL,
                cache_policy=cloudfront.CachePolicy.CACHING_DISABLED,
                origin_request_policy=cloudfront.OriginRequestPolicy.ALL_VIEWER_EXCEPT_HOST_HEADER,
                viewer_protocol_policy=cloudfront.ViewerProtocolPolicy.HTTPS_ONLY,
            ),
            price_class=cloudfront.PriceClass.PRICE_CLASS_100,
        )
        cfn_distribution = distribution.node.default_child
        cfn_distribution.add_property_override(
            "DistributionConfig.Origins.0.OriginAccessControlId",
            origin_access_control.attr_id,
        )
        distribution_arn = self.format_arn(
            service="cloudfront",
            resource="distribution",
            resource_name=distribution.distribution_id,
            arn_format=ArnFormat.SLASH_RESOURCE_NAME,
            region="",
        )
        bot_function.add_permission(
            "InvokeFunctionFromCloudFrontFunctionUrl",
            action="lambda:InvokeFunctionUrl",
            principal=iam.ServicePrincipal("cloudfront.amazonaws.com"),
            source_arn=distribution_arn,
            function_url_auth_type=lambda_.FunctionUrlAuthType.AWS_IAM,
        )
        invoke_function_permission = lambda_.CfnPermission(
            self,
            "InvokeFunctionFromCloudFrontFunctionUrlOnly",
            action="lambda:InvokeFunction",
            function_name=bot_function.function_name,
            principal="cloudfront.amazonaws.com",
            source_arn=distribution_arn,
        )
        invoke_function_permission.add_property_override(
            "InvokedViaFunctionUrl",
            True,
        )

        CfnOutput(
            self,
            "BotEndpointUrl",
            value=Fn.join(
                "",
                [
                    "https://",
                    distribution.distribution_domain_name,
                    webhook_path.value_as_string,
                ],
            ),
            description="CloudFront endpoint to register as the bot webhook endpoint.",
        )
        CfnOutput(
            self,
            "BotCloudFrontDomainName",
            value=distribution.distribution_domain_name,
            description="CloudFront distribution domain name.",
        )
