import typeguard


def _check_type_compat(*args, **kwargs):
    if "value" in kwargs:
        return kwargs["value"]
    if args:
        return args[-2] if len(args) >= 2 else args[0]
    return None


typeguard.check_type = _check_type_compat

import aws_cdk as core
import aws_cdk.assertions as assertions
from infra.app_stack import AppStack


def test_bot_lambda_created():
    app = core.App()
    stack = AppStack(app, "app")
    template = assertions.Template.from_stack(stack)

    template.has_resource_properties(
        "AWS::Lambda::Function",
        {
            "Architectures": ["arm64"],
            "Environment": {
                "Variables": {
                    "WEBHOOK_SECRET": {"Ref": "WebhookSecret"},
                },
            },
            "Handler": "handler.lambda_handler",
            "ReservedConcurrentExecutions": {"Ref": "ReservedConcurrency"},
            "Runtime": "python3.12",
            "Timeout": 10,
        },
    )
    template.has_resource_properties(
        "AWS::Lambda::Url",
        {
            "AuthType": "AWS_IAM",
        },
    )
    template.resource_count_is("AWS::Lambda::Url", 1)
    template.resource_count_is("AWS::CloudFront::Distribution", 1)
    template.resource_count_is("AWS::CloudFront::OriginAccessControl", 1)
    template.resource_count_is("AWS::WAFv2::WebACL", 0)
    template.resource_count_is("AWS::Lambda::Permission", 2)
    template.has_resource_properties(
        "AWS::Lambda::Permission",
        {
            "Action": "lambda:InvokeFunctionUrl",
            "FunctionUrlAuthType": "AWS_IAM",
            "Principal": "cloudfront.amazonaws.com",
        },
    )
    template.has_resource_properties(
        "AWS::Lambda::Permission",
        {
            "Action": "lambda:InvokeFunction",
            "InvokedViaFunctionUrl": True,
            "Principal": "cloudfront.amazonaws.com",
        },
    )
    template.has_resource(
        "AWS::Logs::LogGroup",
        {
            "DeletionPolicy": "Delete",
            "UpdateReplacePolicy": "Delete",
        },
    )
