#!/usr/bin/env node
// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import 'source-map-support/register';
import * as cdk from 'aws-cdk-lib';
import { SemanticLayerStack } from '../lib/semantic-layer-stack';

const app = new cdk.App();

const env = {
  account: process.env.CDK_DEFAULT_ACCOUNT,
  region: process.env.CDK_DEFAULT_REGION,
};

new SemanticLayerStack(app, 'SemanticLayer', {
  env,
  description: 'Unified Semantic Layer: VPC, RDS, Neptune, OpenSearch, Lambda, API Gateway, Step Functions',
});

cdk.Tags.of(app).add('Project', 'SemanticLayer');
cdk.Tags.of(app).add('ManagedBy', 'CDK');

app.synth();
