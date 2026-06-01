#!/usr/bin/env python3
import os

import aws_cdk as cdk
from infra.app_stack import AppStack

app = cdk.App()
AppStack(
    app,
    "AppStack",
    env=cdk.Environment(
        account=os.getenv("CDK_DEFAULT_ACCOUNT"),
        region="us-east-1",
    ),
)

app.synth()
