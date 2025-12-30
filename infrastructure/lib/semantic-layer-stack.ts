// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import * as cdk from 'aws-cdk-lib';
import { Construct } from 'constructs';
import * as ec2 from 'aws-cdk-lib/aws-ec2';
import * as rds from 'aws-cdk-lib/aws-rds';
import * as glue from 'aws-cdk-lib/aws-glue';
import * as lambda from 'aws-cdk-lib/aws-lambda';
import * as iam from 'aws-cdk-lib/aws-iam';
import * as logs from 'aws-cdk-lib/aws-logs';
import * as apigateway from 'aws-cdk-lib/aws-apigateway';
import * as neptune from '@aws-cdk/aws-neptune-alpha';
import * as agentcore from '@aws-cdk/aws-bedrock-agentcore-alpha';
import * as s3 from 'aws-cdk-lib/aws-s3';
import * as opensearch from 'aws-cdk-lib/aws-opensearchservice';
import * as elasticache from 'aws-cdk-lib/aws-elasticache';
import * as dynamodb from 'aws-cdk-lib/aws-dynamodb';
import * as stepfunctions from 'aws-cdk-lib/aws-stepfunctions';
import * as tasks from 'aws-cdk-lib/aws-stepfunctions-tasks';
import * as events from 'aws-cdk-lib/aws-events';
import * as targets from 'aws-cdk-lib/aws-events-targets';
import * as sns from 'aws-cdk-lib/aws-sns';
import * as fs from 'fs';
import * as path from 'path';

export class SemanticLayerStack extends cdk.Stack {
  constructor(scope: Construct, id: string, props?: cdk.StackProps) {
    super(scope, id, props);

    // =============================================
    // Stack Parameters
    // =============================================

    // Database name parameter - can be set via CDK context or defaults to 'northwind'
    const databaseName = this.node.tryGetContext('databaseName') || 'northwind';
    const catalogName = `${databaseName}-catalog`;
    const connectionName = `${databaseName}-rds-connection`;
    const crawlerName = `${databaseName}-schema-crawler`;
    const secretName = `${databaseName}-db-credentials`;

    // =============================================
    // VPC & Networking
    // =============================================
    const vpc = new ec2.Vpc(this, 'VPC', {
      maxAzs: 3,
      natGateways: 1,
      subnetConfiguration: [
        { cidrMask: 24, name: 'Public', subnetType: ec2.SubnetType.PUBLIC },
        { cidrMask: 24, name: 'Private', subnetType: ec2.SubnetType.PRIVATE_WITH_EGRESS },
        { cidrMask: 24, name: 'Database', subnetType: ec2.SubnetType.PRIVATE_WITH_EGRESS },
      ],
    });

    // AgentCore supports specific AZ IDs per region. See README for mapping instructions.
    // Get AgentCore-supported AZ names from context (account-specific mapping)
    const agentCoreAz1 = this.node.tryGetContext('agentCoreAz1');
    const agentCoreAz2 = this.node.tryGetContext('agentCoreAz2');
    const agentCoreAz3 = this.node.tryGetContext('agentCoreAz3');

    if (!agentCoreAz1 || !agentCoreAz2 || !agentCoreAz3) {
      throw new Error(
        'AgentCore-supported availability zones must be specified in CDK context.\n' +
        'Run this command to find your account-specific AZ mapping:\n' +
        '  aws ec2 describe-availability-zones --region ' + this.region + ' --query "AvailabilityZones[*].[ZoneName, ZoneId, State]" --output table\n' +
        'Then set the AZ names in cdk.context.json or pass via command line:\n' +
        '  For us-east-1, map use1-az1, use1-az2, and use1-az4 to your AZ names\n' +
        '  Example: -c agentCoreAz1=us-east-1a -c agentCoreAz2=us-east-1b -c agentCoreAz3=us-east-1d'
      );
    }

    // Select only private subnets in AgentCore-supported AZs
    const agentCoreSubnets = vpc.selectSubnets({
      subnetType: ec2.SubnetType.PRIVATE_WITH_EGRESS,
      availabilityZones: [agentCoreAz1, agentCoreAz2, agentCoreAz3],
    });

    vpc.addGatewayEndpoint('S3Endpoint', {
      service: ec2.GatewayVpcEndpointAwsService.S3,
      subnets: [{ subnetType: ec2.SubnetType.PRIVATE_WITH_EGRESS }],
    });

    // =============================================
    // S3 Buckets
    // =============================================
    const dataBucket = new s3.Bucket(this, 'DataBucket', {
      bucketName: `semantic-layer-data-${this.account}-${this.region}`,
      removalPolicy: cdk.RemovalPolicy.DESTROY,
      autoDeleteObjects: true,
    });
    dataBucket.enableEventBridgeNotification();

    const vectorBucket = new s3.Bucket(this, 'VectorBucket', {
      bucketName: `semantic-vectors-${this.account}-${this.region}`,
      removalPolicy: cdk.RemovalPolicy.DESTROY,
      autoDeleteObjects: true,
    });

    const schemaSnapshotsBucket = new s3.Bucket(this, 'SchemaSnapshotsBucket', {
      bucketName: `semantic-schema-snapshots-${this.account}-${this.region}`,
      versioned: true,
      removalPolicy: cdk.RemovalPolicy.DESTROY,
      autoDeleteObjects: true,
    });

    // =============================================
    // Security Groups
    // =============================================
    const rdsSecurityGroup = new ec2.SecurityGroup(this, 'RdsSecurityGroup', {
      vpc,
      description: 'Security group for RDS Aurora Postgres',
      allowAllOutbound: false,
    });

    const neptuneSecurityGroup = new ec2.SecurityGroup(this, 'NeptuneSecurityGroup', {
      vpc,
      description: 'Security group for Neptune graph database',
      allowAllOutbound: false,
    });

    const lambdaSecurityGroup = new ec2.SecurityGroup(this, 'LambdaSecurityGroup', {
      vpc,
      description: 'Security group for Lambda functions',
      allowAllOutbound: true,
    });

    const glueSecurityGroup = new ec2.SecurityGroup(this, 'GlueSecurityGroup', {
      vpc,
      description: 'Security group for Glue crawlers',
      allowAllOutbound: true,
    });
    glueSecurityGroup.addIngressRule(glueSecurityGroup, ec2.Port.allTraffic(), 'Glue self-referencing');

    rdsSecurityGroup.addIngressRule(lambdaSecurityGroup, ec2.Port.tcp(5432), 'Lambda to RDS');
    rdsSecurityGroup.addIngressRule(glueSecurityGroup, ec2.Port.tcp(5432), 'Glue to RDS');
    neptuneSecurityGroup.addIngressRule(lambdaSecurityGroup, ec2.Port.tcp(8182), 'Lambda to Neptune');

    // =============================================
    // RDS Aurora Postgres
    // =============================================
    const parameterGroup = new rds.ParameterGroup(this, 'AuroraParameterGroup', {
      engine: rds.DatabaseClusterEngine.auroraPostgres({ version: rds.AuroraPostgresEngineVersion.VER_16_8 }),
      parameters: { 'password_encryption': 'md5' },
    });

    const rdsCluster = new rds.DatabaseCluster(this, 'RdsCluster', {
      engine: rds.DatabaseClusterEngine.auroraPostgres({ version: rds.AuroraPostgresEngineVersion.VER_16_8 }),
      parameterGroup,
      vpc,
      vpcSubnets: { subnetGroupName: 'Database' },
      securityGroups: [rdsSecurityGroup],
      serverlessV2MinCapacity: 0.5,
      serverlessV2MaxCapacity: 2,
      writer: rds.ClusterInstance.serverlessV2('writer'),
      credentials: rds.Credentials.fromGeneratedSecret('postgres', { secretName }),
      defaultDatabaseName: databaseName,
      deletionProtection: false,
      backup: { retention: cdk.Duration.days(7) },
      enableDataApi: true,
    });

    // =============================================
    // Neptune Graph Database
    // =============================================
    const neptuneSubnetGroup = new neptune.SubnetGroup(this, 'NeptuneSubnetGroup', {
      vpc,
      vpcSubnets: { subnetGroupName: 'Database' },
      removalPolicy: cdk.RemovalPolicy.DESTROY,
    });

    const neptuneBulkLoadRole = new iam.Role(this, 'NeptuneBulkLoadRole', {
      assumedBy: new iam.ServicePrincipal('rds.amazonaws.com'),
    });
    dataBucket.grantRead(neptuneBulkLoadRole);

    const neptuneCluster = new neptune.DatabaseCluster(this, 'NeptuneCluster', {
      vpc,
      instanceType: neptune.InstanceType.T3_MEDIUM,
      subnetGroup: neptuneSubnetGroup,
      securityGroups: [neptuneSecurityGroup],
      deletionProtection: false,
      associatedRoles: [neptuneBulkLoadRole],
      removalPolicy: cdk.RemovalPolicy.DESTROY,
    });

    // =============================================
    // OpenSearch
    // =============================================
    const openSearchSecurityGroup = new ec2.SecurityGroup(this, 'OpenSearchSecurityGroup', {
      vpc,
      description: 'Security group for OpenSearch',
      allowAllOutbound: false,
    });
    openSearchSecurityGroup.addIngressRule(lambdaSecurityGroup, ec2.Port.tcp(443), 'Lambda to OpenSearch');

    const openSearchDomain = new opensearch.Domain(this, 'OpenSearchDomain', {
      version: opensearch.EngineVersion.OPENSEARCH_2_3,
      capacity: { dataNodes: 1, dataNodeInstanceType: 't3.small.search', multiAzWithStandbyEnabled: false },
      vpc,
      vpcSubnets: [{ subnets: [vpc.privateSubnets[0]] }],
      securityGroups: [openSearchSecurityGroup],
      ebs: { volumeSize: 20, volumeType: ec2.EbsDeviceVolumeType.GP3 },
      nodeToNodeEncryption: true,
      encryptionAtRest: { enabled: true },
      enforceHttps: true,
      removalPolicy: cdk.RemovalPolicy.DESTROY,
    });

    // =============================================
    // ElastiCache Redis
    // =============================================
    const redisSubnetGroup = new elasticache.CfnSubnetGroup(this, 'RedisSubnetGroup', {
      description: 'Subnet group for Redis',
      subnetIds: vpc.privateSubnets.map(s => s.subnetId),
    });

    const redisSecurityGroup = new ec2.SecurityGroup(this, 'RedisSecurityGroup', {
      vpc,
      description: 'Security group for Redis',
    });
    redisSecurityGroup.addIngressRule(lambdaSecurityGroup, ec2.Port.tcp(6379), 'Lambda to Redis');

    const redisCluster = new elasticache.CfnCacheCluster(this, 'RedisCluster', {
      cacheNodeType: 'cache.t3.micro',
      engine: 'redis',
      numCacheNodes: 1,
      vpcSecurityGroupIds: [redisSecurityGroup.securityGroupId],
      cacheSubnetGroupName: redisSubnetGroup.ref,
    });

    // =============================================
    // DynamoDB Tables
    // =============================================
    const executionsTable = new dynamodb.Table(this, 'ExecutionsTable', {
      tableName: 'agent-executions',
      partitionKey: { name: 'execution_id', type: dynamodb.AttributeType.STRING },
      billingMode: dynamodb.BillingMode.PAY_PER_REQUEST,
      removalPolicy: cdk.RemovalPolicy.DESTROY,
      timeToLiveAttribute: 'ttl',
    });
    executionsTable.addGlobalSecondaryIndex({
      indexName: 'status-index',
      partitionKey: { name: 'status', type: dynamodb.AttributeType.STRING },
      sortKey: { name: 'created_at', type: dynamodb.AttributeType.STRING },
    });

    const executionLocksTable = new dynamodb.Table(this, 'ExecutionLocksTable', {
      tableName: 'SemanticLayerExecutionLocks',
      partitionKey: { name: 'workflow_name', type: dynamodb.AttributeType.STRING },
      billingMode: dynamodb.BillingMode.PAY_PER_REQUEST,
      timeToLiveAttribute: 'ttl',
      removalPolicy: cdk.RemovalPolicy.DESTROY,
    });

    const metadataTable = new dynamodb.Table(this, 'MetadataTable', {
      tableName: 'SemanticLayerProcessingMetadata',
      partitionKey: { name: 'execution_id', type: dynamodb.AttributeType.STRING },
      sortKey: { name: 'timestamp', type: dynamodb.AttributeType.STRING },
      billingMode: dynamodb.BillingMode.PAY_PER_REQUEST,
      timeToLiveAttribute: 'ttl',
      removalPolicy: cdk.RemovalPolicy.DESTROY,
    });

    // Schema management DynamoDB tables
    const glueSchemaSnapshotsTable = new dynamodb.Table(this, 'GlueSchemaSnapshotsTable', {
      tableName: 'glue-schema-snapshots',
      partitionKey: { name: 'snapshot_id', type: dynamodb.AttributeType.STRING },
      sortKey: { name: 'timestamp', type: dynamodb.AttributeType.STRING },
      billingMode: dynamodb.BillingMode.PAY_PER_REQUEST,
      removalPolicy: cdk.RemovalPolicy.DESTROY,
    });

    const schemaChangeProposalsTable = new dynamodb.Table(this, 'SchemaChangeProposalsTable', {
      tableName: 'schema-change-proposals',
      partitionKey: { name: 'proposal_id', type: dynamodb.AttributeType.STRING },
      sortKey: { name: 'created_at', type: dynamodb.AttributeType.STRING },
      billingMode: dynamodb.BillingMode.PAY_PER_REQUEST,
      removalPolicy: cdk.RemovalPolicy.DESTROY,
    });
    schemaChangeProposalsTable.addGlobalSecondaryIndex({
      indexName: 'status-index',
      partitionKey: { name: 'status', type: dynamodb.AttributeType.STRING },
      sortKey: { name: 'created_at', type: dynamodb.AttributeType.STRING },
    });

    const neptuneSchemaVersionsTable = new dynamodb.Table(this, 'NeptuneSchemaVersionsTable', {
      tableName: 'neptune-schema-versions',
      partitionKey: { name: 'version_id', type: dynamodb.AttributeType.STRING },
      sortKey: { name: 'applied_at', type: dynamodb.AttributeType.STRING },
      billingMode: dynamodb.BillingMode.PAY_PER_REQUEST,
      removalPolicy: cdk.RemovalPolicy.DESTROY,
    });

    const schemaChangeAuditLogTable = new dynamodb.Table(this, 'SchemaChangeAuditLogTable', {
      tableName: 'schema-change-audit-log',
      partitionKey: { name: 'change_id', type: dynamodb.AttributeType.STRING },
      sortKey: { name: 'timestamp', type: dynamodb.AttributeType.STRING },
      billingMode: dynamodb.BillingMode.PAY_PER_REQUEST,
      removalPolicy: cdk.RemovalPolicy.DESTROY,
      stream: dynamodb.StreamViewType.NEW_AND_OLD_IMAGES,
    });
    schemaChangeAuditLogTable.addGlobalSecondaryIndex({
      indexName: 'operation-index',
      partitionKey: { name: 'operation', type: dynamodb.AttributeType.STRING },
      sortKey: { name: 'timestamp', type: dynamodb.AttributeType.STRING },
    });

    // =============================================
    // IAM Roles
    // =============================================
    const lambdaRole = new iam.Role(this, 'LambdaRole', {
      assumedBy: new iam.ServicePrincipal('lambda.amazonaws.com'),
      managedPolicies: [
        iam.ManagedPolicy.fromAwsManagedPolicyName('service-role/AWSLambdaVPCAccessExecutionRole'),
      ],
    });

    lambdaRole.addToPolicy(new iam.PolicyStatement({
      actions: [
        'rds-db:connect', 'rds-data:*', 'neptune-db:*', 'glue:*',
        'secretsmanager:GetSecretValue', 's3:*', 'bedrock:*',
        'comprehend:*', 'textract:*', 'es:*', 'lambda:InvokeFunction',
        'dynamodb:*', 'states:*', 'sns:*', 'events:PutEvents',
        'cloudwatch:PutMetricData',
      ],
      resources: ['*'],
    }));

    // =============================================
    // SNS Topic
    // =============================================
    const schemaChangeTopic = new sns.Topic(this, 'SchemaChangeTopic', {
      topicName: 'schema-change-notifications',
      displayName: 'Schema Change Notifications',
    });

    // =============================================
    // Glue
    // =============================================
    const glueDatabase = new glue.CfnDatabase(this, 'GlueDatabase', {
      catalogId: this.account,
      databaseInput: { name: catalogName },
    });

    const glueRole = new iam.Role(this, 'GlueRole', {
      assumedBy: new iam.ServicePrincipal('glue.amazonaws.com'),
      managedPolicies: [iam.ManagedPolicy.fromAwsManagedPolicyName('service-role/AWSGlueServiceRole')],
    });
    glueRole.addToPolicy(new iam.PolicyStatement({
      actions: ['rds:*', 'neptune-db:*', 's3:*', 'secretsmanager:*'],
      resources: ['*'],
    }));
    dataBucket.grantReadWrite(glueRole);

    const glueConnection = new glue.CfnConnection(this, 'GlueConnection', {
      catalogId: this.account,
      connectionInput: {
        name: connectionName,
        connectionType: 'JDBC',
        connectionProperties: {
          JDBC_CONNECTION_URL: `jdbc:postgresql://${rdsCluster.clusterEndpoint.hostname}:5432/${databaseName}`,
          USERNAME: 'postgres',
          PASSWORD: `{{resolve:secretsmanager:${rdsCluster.secret?.secretArn}:SecretString:password}}`,
        },
        physicalConnectionRequirements: {
          availabilityZone: vpc.availabilityZones[0],
          securityGroupIdList: [glueSecurityGroup.securityGroupId],
          subnetId: vpc.selectSubnets({ subnetType: ec2.SubnetType.PRIVATE_WITH_EGRESS }).subnetIds[0],
        },
      },
    });

    const glueCrawler = new glue.CfnCrawler(this, 'GlueCrawler', {
      name: crawlerName,
      role: glueRole.roleArn,
      databaseName: glueDatabase.ref,
      targets: {
        jdbcTargets: [{ connectionName: glueConnection.ref, path: `${databaseName}/%` }],
      },
    });

    // =============================================
    // Lambda Functions
    // =============================================
    const createLambda = (id: string, dir: string, runtime: lambda.Runtime, timeout: number, memory: number, env: any) => {
      return new lambda.Function(this, id, {
        runtime,
        handler: 'index.lambda_handler',
        code: lambda.Code.fromAsset(`../src/lambda/${dir}`, {
          bundling: {
            image: runtime.bundlingImage,
            platform: 'linux/amd64',
            command: [
              'bash', '-c',
              'pip install --platform manylinux2014_x86_64 --only-binary=:all: --upgrade -r requirements.txt -t /asset-output && cp -au . /asset-output'
            ],
          },
        }),
        vpc,
        vpcSubnets: { subnetType: ec2.SubnetType.PRIVATE_WITH_EGRESS },
        securityGroups: [lambdaSecurityGroup],
        role: lambdaRole,
        timeout: cdk.Duration.minutes(timeout),
        memorySize: memory,
        environment: env,
        logGroup: new logs.LogGroup(this, `${id}LogGroup`, {
          logGroupName: `/aws/lambda/${id}`,
          retention: logs.RetentionDays.TWO_WEEKS,
          removalPolicy: cdk.RemovalPolicy.DESTROY,
        }),
      });
    };

    // Base environment for all Lambda functions
    const baseEnv = {
      RDS_CLUSTER_ARN: rdsCluster.clusterArn,
      RDS_SECRET_ARN: rdsCluster.secret?.secretArn || '',
      NEPTUNE_ENDPOINT: neptuneCluster.clusterEndpoint.socketAddress,
      DATABASE_NAME: databaseName,
      DATA_BUCKET: dataBucket.bucketName,
      BEDROCK_REGION: this.region,
      OPENSEARCH_ENDPOINT: openSearchDomain.domainEndpoint,
      VECTOR_BUCKET: vectorBucket.bucketName,
      REDIS_ENDPOINT: redisCluster.attrRedisEndpointAddress,
    };

    const discoveryLambda = createLambda('Discovery', 'discovery', lambda.Runtime.PYTHON_3_12, 5, 512, { ...baseEnv, GLUE_DATABASE: glueDatabase.ref });
    const ingestionLambda = createLambda('Ingestion', 'ingestion', lambda.Runtime.PYTHON_3_12, 15, 1024, { ...baseEnv, GLUE_DATABASE: glueDatabase.ref });
    const documentProcessingLambda = createLambda('DocumentProcessing', 'document-processing', lambda.Runtime.PYTHON_3_12, 10, 2048, baseEnv);
    const neptunePopulatorLambda = createLambda('NeptunePopulator', 'neptune-populator', lambda.Runtime.PYTHON_3_12, 15, 1024, baseEnv);
    const bedrockLambda = createLambda('Bedrock', 'bedrock-integration', lambda.Runtime.PYTHON_3_12, 10, 2048, baseEnv);
    const vectorLambda = createLambda('VectorEmbeddings', 'vector-embeddings', lambda.Runtime.PYTHON_3_12, 15, 3008, baseEnv);
    const reasoningLambda = createLambda('Reasoning', 'multi-hop-reasoning', lambda.Runtime.PYTHON_3_12, 15, 2048, baseEnv);
    const mcpAgentsLambda = createLambda('MCPAgents', 'mcp-agents', lambda.Runtime.PYTHON_3_12, 10, 1024, baseEnv);

    // =============================================
    // AgentCore Runtimes: Create specialized agents first
    // =============================================

    // Multi-Hop Reasoning Runtime
    const reasoningRuntimeRole = new iam.Role(this, 'ReasoningRuntimeRole', {
      assumedBy: new iam.ServicePrincipal('bedrock-agentcore.amazonaws.com'),
      managedPolicies: [iam.ManagedPolicy.fromAwsManagedPolicyName('CloudWatchLogsFullAccess')],
    });
    reasoningRuntimeRole.addToPolicy(new iam.PolicyStatement({
      effect: iam.Effect.ALLOW,
      actions: ['bedrock:InvokeModel', 'bedrock:InvokeModelWithResponseStream'],
      resources: [`arn:aws:bedrock:*::foundation-model/*`, `arn:aws:bedrock:${this.region}:${this.account}:*`],
    }));
    reasoningRuntimeRole.addToPolicy(new iam.PolicyStatement({
      effect: iam.Effect.ALLOW,
      actions: ['neptune-db:*'],
      resources: [`arn:aws:neptune-db:${this.region}:${this.account}:*`],
    }));

    const reasoningRuntime = new agentcore.Runtime(this, 'ReasoningRuntime', {
      runtimeName: 'semantic_layer_reasoning',
      agentRuntimeArtifact: agentcore.AgentRuntimeArtifact.fromAsset(path.join(__dirname, '../../src/agentcore/multi-hop-reasoning')),
      networkConfiguration: agentcore.RuntimeNetworkConfiguration.usingVpc(this, {
        vpc: vpc,
        vpcSubnets: { subnets: agentCoreSubnets.subnets },
        securityGroups: [lambdaSecurityGroup],
      }),
      executionRole: reasoningRuntimeRole,
      description: 'Multi-Hop Reasoning Agent on AgentCore Runtime',
      environmentVariables: { ...baseEnv, NEPTUNE_ENDPOINT: neptuneCluster.clusterEndpoint.socketAddress, BEDROCK_REGION: this.region },
    });

    // Vector Embeddings Runtime
    const vectorRuntimeRole = new iam.Role(this, 'VectorRuntimeRole', {
      assumedBy: new iam.ServicePrincipal('bedrock-agentcore.amazonaws.com'),
      managedPolicies: [iam.ManagedPolicy.fromAwsManagedPolicyName('CloudWatchLogsFullAccess')],
    });
    vectorRuntimeRole.addToPolicy(new iam.PolicyStatement({
      effect: iam.Effect.ALLOW,
      actions: ['bedrock:InvokeModel', 'bedrock:InvokeModelWithResponseStream'],
      resources: [`arn:aws:bedrock:*::foundation-model/*`, `arn:aws:bedrock:${this.region}:${this.account}:*`],
    }));
    vectorRuntimeRole.addToPolicy(new iam.PolicyStatement({
      effect: iam.Effect.ALLOW,
      actions: ['es:*'],
      resources: [`arn:aws:es:${this.region}:${this.account}:*`],
    }));
    vectorRuntimeRole.addToPolicy(new iam.PolicyStatement({
      effect: iam.Effect.ALLOW,
      actions: ['s3:GetObject', 's3:ListBucket'],
      resources: [dataBucket.bucketArn, `${dataBucket.bucketArn}/*`],
    }));

    const vectorRuntime = new agentcore.Runtime(this, 'VectorRuntime', {
      runtimeName: 'semantic_layer_vector',
      agentRuntimeArtifact: agentcore.AgentRuntimeArtifact.fromAsset(path.join(__dirname, '../../src/agentcore/vector-embeddings')),
      networkConfiguration: agentcore.RuntimeNetworkConfiguration.usingVpc(this, {
        vpc: vpc,
        vpcSubnets: { subnets: agentCoreSubnets.subnets },
        securityGroups: [lambdaSecurityGroup],
      }),
      executionRole: vectorRuntimeRole,
      description: 'Vector Embeddings Agent on AgentCore Runtime',
      environmentVariables: { ...baseEnv, OPENSEARCH_ENDPOINT: openSearchDomain.domainEndpoint, DATA_BUCKET_NAME: dataBucket.bucketName },
    });

    // Bedrock Integration Runtime
    const bedrockRuntimeRole = new iam.Role(this, 'BedrockRuntimeRole', {
      assumedBy: new iam.ServicePrincipal('bedrock-agentcore.amazonaws.com'),
      managedPolicies: [iam.ManagedPolicy.fromAwsManagedPolicyName('CloudWatchLogsFullAccess')],
    });
    bedrockRuntimeRole.addToPolicy(new iam.PolicyStatement({
      effect: iam.Effect.ALLOW,
      actions: ['bedrock:InvokeModel', 'bedrock:InvokeModelWithResponseStream'],
      resources: [`arn:aws:bedrock:*::foundation-model/*`, `arn:aws:bedrock:${this.region}:${this.account}:*`],
    }));
    bedrockRuntimeRole.addToPolicy(new iam.PolicyStatement({
      effect: iam.Effect.ALLOW,
      actions: ['secretsmanager:GetSecretValue'],
      resources: [rdsCluster.secret?.secretArn || '*'],
    }));
    bedrockRuntimeRole.addToPolicy(new iam.PolicyStatement({
      effect: iam.Effect.ALLOW,
      actions: ['s3:*'],
      resources: [vectorBucket.bucketArn, `${vectorBucket.bucketArn}/*`],
    }));

    const bedrockIntegrationRuntime = new agentcore.Runtime(this, 'BedrockIntegrationRuntime', {
      runtimeName: 'semantic_layer_bedrock',
      agentRuntimeArtifact: agentcore.AgentRuntimeArtifact.fromAsset(path.join(__dirname, '../../src/agentcore/bedrock-integration')),
      networkConfiguration: agentcore.RuntimeNetworkConfiguration.usingVpc(this, {
        vpc: vpc,
        vpcSubnets: { subnets: agentCoreSubnets.subnets },
        securityGroups: [lambdaSecurityGroup],
      }),
      executionRole: bedrockRuntimeRole,
      description: 'Bedrock Integration Agent on AgentCore Runtime',
      environmentVariables: {
        ...baseEnv,
        RDS_SECRET_ARN: rdsCluster.secret?.secretArn || '',
        VECTOR_BUCKET: vectorBucket.bucketName,
        OPENSEARCH_ENDPOINT: openSearchDomain.domainEndpoint,
        REDIS_ENDPOINT: redisCluster.attrRedisEndpointAddress,
        BEDROCK_REGION: this.region
      },
    });

    // =============================================
    // AgentCore Runtime: Agent Orchestrator
    // =============================================

    // Create IAM role for AgentCore Runtime
    const orchestratorRuntimeRole = new iam.Role(this, 'OrchestratorRuntimeRole', {
      assumedBy: new iam.ServicePrincipal('bedrock-agentcore.amazonaws.com'),
      managedPolicies: [
        iam.ManagedPolicy.fromAwsManagedPolicyName('CloudWatchLogsFullAccess'),
      ],
    });

    // Grant permissions for the runtime to access required services
    rdsCluster.grantDataApiAccess(orchestratorRuntimeRole);
    dataBucket.grantReadWrite(orchestratorRuntimeRole);
    vectorBucket.grantReadWrite(orchestratorRuntimeRole);
    executionsTable.grantReadWriteData(orchestratorRuntimeRole);

    // Grant Bedrock model invocation
    orchestratorRuntimeRole.addToPolicy(new iam.PolicyStatement({
      effect: iam.Effect.ALLOW,
      actions: [
        'bedrock:InvokeModel',
        'bedrock:InvokeModelWithResponseStream',
      ],
      resources: [
        `arn:aws:bedrock:*::foundation-model/*`,
        `arn:aws:bedrock:*:${this.account}:inference-profile/*`,
        `arn:aws:bedrock:${this.region}:${this.account}:*`,
      ],
    }));

    // Grant permission to invoke other AgentCore Runtimes (will be populated after other runtimes are created)
    orchestratorRuntimeRole.addToPolicy(new iam.PolicyStatement({
      effect: iam.Effect.ALLOW,
      actions: ['bedrock-agentcore:InvokeAgentRuntime'],
      resources: [`arn:aws:bedrock-agentcore:${this.region}:${this.account}:runtime/*`],
    }));

    // Grant permission to invoke Lambda functions (use wildcard to avoid circular dependencies)
    orchestratorRuntimeRole.addToPolicy(new iam.PolicyStatement({
      effect: iam.Effect.ALLOW,
      actions: ['lambda:InvokeFunction'],
      resources: [`arn:aws:lambda:${this.region}:${this.account}:function:*`],
    }));

    // Create AgentCore Runtime for Orchestrator using L2 construct
    const orchestratorRuntime = new agentcore.Runtime(this, 'OrchestratorRuntime', {
      runtimeName: 'semantic_layer_orchestrator',
      agentRuntimeArtifact: agentcore.AgentRuntimeArtifact.fromAsset(
        path.join(__dirname, '../../src/agentcore/agent-orchestrator')
      ),
      networkConfiguration: agentcore.RuntimeNetworkConfiguration.usingVpc(this, {
        vpc: vpc,
        vpcSubnets: { subnets: agentCoreSubnets.subnets },
        securityGroups: [lambdaSecurityGroup],
      }),
      executionRole: orchestratorRuntimeRole,
      description: 'Semantic Layer Orchestrator running on AgentCore Runtime',
      environmentVariables: {
        ...baseEnv,
        EXECUTIONS_TABLE: executionsTable.tableName,
        // Runtime ARNs for AgentCore-based agents
        REASONING_RUNTIME_ARN: reasoningRuntime.agentRuntimeArn,
        VECTOR_RUNTIME_ARN: vectorRuntime.agentRuntimeArn,
        BEDROCK_RUNTIME_ARN: bedrockIntegrationRuntime.agentRuntimeArn,
        // Lambda ARNs for backward compatibility (legacy agents not yet migrated)
        REASONING_LAMBDA_ARN: reasoningLambda.functionArn,
        VECTOR_LAMBDA_ARN: vectorLambda.functionArn,
        BEDROCK_LAMBDA_ARN: bedrockLambda.functionArn,
      },
    });

    // =============================================
    // Discovery Agent Runtimes (Phase 2-4)
    // =============================================

    // Schema Discovery Agent Runtime
    const schemaDiscoveryRuntime = new agentcore.Runtime(this, 'SchemaDiscoveryRuntime', {
      runtimeName: 'schema_discovery_agent',
      agentRuntimeArtifact: agentcore.AgentRuntimeArtifact.fromAsset(
        path.join(__dirname, '../../src/agents/schema-discovery-agent')
      ),
    });

    // Entity Discovery Agent Runtime
    const entityDiscoveryRuntime = new agentcore.Runtime(this, 'EntityDiscoveryRuntime', {
      runtimeName: 'entity_discovery_agent',
      agentRuntimeArtifact: agentcore.AgentRuntimeArtifact.fromAsset(
        path.join(__dirname, '../../src/agents/entity-discovery-agent')
      ),
    });

    // Entity Resolution Agent Runtime
    const entityResolutionRuntime = new agentcore.Runtime(this, 'EntityResolutionRuntime', {
      runtimeName: 'entity_resolution_agent',
      agentRuntimeArtifact: agentcore.AgentRuntimeArtifact.fromAsset(
        path.join(__dirname, '../../src/agents/entity-resolution-agent')
      ),
    });

    // =============================================
    // DynamoDB Cache Tables for Discovery Proxies
    // =============================================

    // Schema Discovery Cache Table
    const schemaDiscoveryCacheTable = new dynamodb.Table(this, 'SchemaDiscoveryCache', {
      tableName: 'schema-discovery-cache',
      partitionKey: { name: 'cache_key', type: dynamodb.AttributeType.STRING },
      billingMode: dynamodb.BillingMode.PAY_PER_REQUEST,
      timeToLiveAttribute: 'ttl',
      removalPolicy: cdk.RemovalPolicy.DESTROY,
    });

    // Add GSI for database_name to enable cache invalidation
    schemaDiscoveryCacheTable.addGlobalSecondaryIndex({
      indexName: 'DatabaseNameIndex',
      partitionKey: { name: 'database_name', type: dynamodb.AttributeType.STRING },
      projectionType: dynamodb.ProjectionType.ALL,
    });

    // Entity Discovery Cache Table
    const entityDiscoveryCacheTable = new dynamodb.Table(this, 'EntityDiscoveryCache', {
      tableName: 'entity-discovery-cache',
      partitionKey: { name: 'cache_key', type: dynamodb.AttributeType.STRING },
      billingMode: dynamodb.BillingMode.PAY_PER_REQUEST,
      timeToLiveAttribute: 'ttl',
      removalPolicy: cdk.RemovalPolicy.DESTROY,
    });

    entityDiscoveryCacheTable.addGlobalSecondaryIndex({
      indexName: 'DatabaseNameIndex',
      partitionKey: { name: 'database_name', type: dynamodb.AttributeType.STRING },
      projectionType: dynamodb.ProjectionType.ALL,
    });

    // Entity Resolution Cache Table
    const entityResolutionCacheTable = new dynamodb.Table(this, 'EntityResolutionCache', {
      tableName: 'entity-resolution-cache',
      partitionKey: { name: 'cache_key', type: dynamodb.AttributeType.STRING },
      billingMode: dynamodb.BillingMode.PAY_PER_REQUEST,
      timeToLiveAttribute: 'ttl',
      removalPolicy: cdk.RemovalPolicy.DESTROY,
    });

    entityResolutionCacheTable.addGlobalSecondaryIndex({
      indexName: 'DatabaseNameIndex',
      partitionKey: { name: 'database_name', type: dynamodb.AttributeType.STRING },
      projectionType: dynamodb.ProjectionType.ALL,
    });

    // =============================================
    // Discovery Proxy Lambdas
    // =============================================

    // Schema Discovery Proxy Lambda
    const schemaDiscoveryProxyRole = new iam.Role(this, 'SchemaDiscoveryProxyRole', {
      assumedBy: new iam.ServicePrincipal('lambda.amazonaws.com'),
      managedPolicies: [
        iam.ManagedPolicy.fromAwsManagedPolicyName('service-role/AWSLambdaBasicExecutionRole'),
        iam.ManagedPolicy.fromAwsManagedPolicyName('service-role/AWSLambdaVPCAccessExecutionRole'),
      ],
    });

    const schemaDiscoveryProxyLambda = new lambda.Function(this, 'SchemaDiscoveryProxy', {
      runtime: lambda.Runtime.PYTHON_3_12,
      handler: 'index.lambda_handler',
      code: lambda.Code.fromAsset(path.join(__dirname, '../../src/lambda/schema-discovery-proxy'), {
        bundling: {
          image: lambda.Runtime.PYTHON_3_12.bundlingImage,
          platform: 'linux/amd64',
          command: [
            'bash', '-c',
            'pip install --platform manylinux2014_x86_64 --only-binary=:all: --upgrade -r requirements.txt -t /asset-output && cp -au . /asset-output'
          ],
        },
      }),
      role: schemaDiscoveryProxyRole,
      timeout: cdk.Duration.minutes(15),
      memorySize: 512,
      vpc,
      vpcSubnets: { subnetType: ec2.SubnetType.PRIVATE_WITH_EGRESS },
      securityGroups: [lambdaSecurityGroup],
      environment: {
        ...baseEnv,
        AGENT_RUNTIME_ARN: schemaDiscoveryRuntime.agentRuntimeArn,
        CACHE_TABLE_NAME: schemaDiscoveryCacheTable.tableName,
        CACHE_TTL_HOURS: '24',
      },
      logGroup: new logs.LogGroup(this, 'SchemaDiscoveryProxyLogGroup', {
        logGroupName: '/aws/lambda/SchemaDiscoveryProxy',
        retention: logs.RetentionDays.TWO_WEEKS,
        removalPolicy: cdk.RemovalPolicy.DESTROY,
      }),
    });

    schemaDiscoveryProxyLambda.addToRolePolicy(new iam.PolicyStatement({
      effect: iam.Effect.ALLOW,
      actions: ['bedrock-agentcore:InvokeAgentRuntime'],
      resources: [`${schemaDiscoveryRuntime.agentRuntimeArn}*`],
    }));

    schemaDiscoveryProxyLambda.addToRolePolicy(new iam.PolicyStatement({
      effect: iam.Effect.ALLOW,
      actions: ['glue:GetDatabase', 'glue:GetTables', 'glue:GetTable'],
      resources: ['*'],
    }));

    schemaDiscoveryCacheTable.grantReadWriteData(schemaDiscoveryProxyLambda);
    schemaDiscoveryRuntime.grantInvoke(schemaDiscoveryProxyLambda);

    // Entity Discovery Proxy Lambda
    const entityDiscoveryProxyRole = new iam.Role(this, 'EntityDiscoveryProxyRole', {
      assumedBy: new iam.ServicePrincipal('lambda.amazonaws.com'),
      managedPolicies: [
        iam.ManagedPolicy.fromAwsManagedPolicyName('service-role/AWSLambdaBasicExecutionRole'),
        iam.ManagedPolicy.fromAwsManagedPolicyName('service-role/AWSLambdaVPCAccessExecutionRole'),
      ],
    });

    const entityDiscoveryProxyLambda = new lambda.Function(this, 'EntityDiscoveryProxy', {
      runtime: lambda.Runtime.PYTHON_3_12,
      handler: 'index.lambda_handler',
      code: lambda.Code.fromAsset(path.join(__dirname, '../../src/lambda/entity-discovery-proxy'), {
        bundling: {
          image: lambda.Runtime.PYTHON_3_12.bundlingImage,
          platform: 'linux/amd64',
          command: [
            'bash', '-c',
            'pip install --platform manylinux2014_x86_64 --only-binary=:all: --upgrade -r requirements.txt -t /asset-output && cp -au . /asset-output'
          ],
        },
      }),
      role: entityDiscoveryProxyRole,
      timeout: cdk.Duration.minutes(15),
      memorySize: 512,
      vpc,
      vpcSubnets: { subnetType: ec2.SubnetType.PRIVATE_WITH_EGRESS },
      securityGroups: [lambdaSecurityGroup],
      environment: {
        ...baseEnv,
        AGENT_RUNTIME_ARN: entityDiscoveryRuntime.agentRuntimeArn,
        CACHE_TABLE_NAME: entityDiscoveryCacheTable.tableName,
        CACHE_TTL_HOURS: '24',
        SCHEMA_DISCOVERY_FUNCTION: schemaDiscoveryProxyLambda.functionArn,
      },
      logGroup: new logs.LogGroup(this, 'EntityDiscoveryProxyLogGroup', {
        logGroupName: '/aws/lambda/EntityDiscoveryProxy',
        retention: logs.RetentionDays.TWO_WEEKS,
        removalPolicy: cdk.RemovalPolicy.DESTROY,
      }),
    });

    entityDiscoveryProxyLambda.addToRolePolicy(new iam.PolicyStatement({
      effect: iam.Effect.ALLOW,
      actions: ['bedrock-agentcore:InvokeAgentRuntime'],
      resources: [`${entityDiscoveryRuntime.agentRuntimeArn}*`],
    }));

    entityDiscoveryCacheTable.grantReadWriteData(entityDiscoveryProxyLambda);
    entityDiscoveryRuntime.grantInvoke(entityDiscoveryProxyLambda);
    schemaDiscoveryProxyLambda.grantInvoke(entityDiscoveryProxyLambda);
    dataBucket.grantRead(entityDiscoveryProxyLambda);

    // Entity Resolution Proxy Lambda
    const entityResolutionProxyRole = new iam.Role(this, 'EntityResolutionProxyRole', {
      assumedBy: new iam.ServicePrincipal('lambda.amazonaws.com'),
      managedPolicies: [
        iam.ManagedPolicy.fromAwsManagedPolicyName('service-role/AWSLambdaBasicExecutionRole'),
        iam.ManagedPolicy.fromAwsManagedPolicyName('service-role/AWSLambdaVPCAccessExecutionRole'),
      ],
    });

    const entityResolutionProxyLambda = new lambda.Function(this, 'EntityResolutionProxy', {
      runtime: lambda.Runtime.PYTHON_3_12,
      handler: 'index.lambda_handler',
      code: lambda.Code.fromAsset(path.join(__dirname, '../../src/lambda/entity-resolution-proxy'), {
        bundling: {
          image: lambda.Runtime.PYTHON_3_12.bundlingImage,
          platform: 'linux/amd64',
          command: [
            'bash', '-c',
            'pip install --platform manylinux2014_x86_64 --only-binary=:all: --upgrade -r requirements.txt -t /asset-output && cp -au . /asset-output'
          ],
        },
      }),
      role: entityResolutionProxyRole,
      timeout: cdk.Duration.minutes(15),
      memorySize: 512,
      vpc,
      vpcSubnets: { subnetType: ec2.SubnetType.PRIVATE_WITH_EGRESS },
      securityGroups: [lambdaSecurityGroup],
      environment: {
        ...baseEnv,
        AGENT_RUNTIME_ARN: entityResolutionRuntime.agentRuntimeArn,
        CACHE_TABLE_NAME: entityResolutionCacheTable.tableName,
        CACHE_TTL_HOURS: '24',
        ENTITY_DISCOVERY_FUNCTION: entityDiscoveryProxyLambda.functionArn,
      },
      logGroup: new logs.LogGroup(this, 'EntityResolutionProxyLogGroup', {
        logGroupName: '/aws/lambda/EntityResolutionProxy',
        retention: logs.RetentionDays.TWO_WEEKS,
        removalPolicy: cdk.RemovalPolicy.DESTROY,
      }),
    });

    entityResolutionProxyLambda.addToRolePolicy(new iam.PolicyStatement({
      effect: iam.Effect.ALLOW,
      actions: ['bedrock-agentcore:InvokeAgentRuntime'],
      resources: [`${entityResolutionRuntime.agentRuntimeArn}*`],
    }));

    entityResolutionProxyLambda.addToRolePolicy(new iam.PolicyStatement({
      effect: iam.Effect.ALLOW,
      actions: ['rds-data:ExecuteStatement', 'rds-data:BatchExecuteStatement'],
      resources: [rdsCluster.clusterArn],
    }));

    entityResolutionCacheTable.grantReadWriteData(entityResolutionProxyLambda);
    entityResolutionRuntime.grantInvoke(entityResolutionProxyLambda);
    entityDiscoveryProxyLambda.grantInvoke(entityResolutionProxyLambda);
    if (rdsCluster.secret) rdsCluster.secret.grantRead(entityResolutionProxyLambda);
    dataBucket.grantRead(entityResolutionProxyLambda);

    // Create a separate role for the proxy Lambda to avoid circular dependencies
    const proxyLambdaRole = new iam.Role(this, 'ProxyLambdaRole', {
      assumedBy: new iam.ServicePrincipal('lambda.amazonaws.com'),
      managedPolicies: [
        iam.ManagedPolicy.fromAwsManagedPolicyName('service-role/AWSLambdaBasicExecutionRole'),
      ],
    });

    // Create proxy Lambda for API Gateway integration
    const orchestratorProxyLambda = new lambda.Function(this, 'OrchestratorProxy', {
      runtime: lambda.Runtime.PYTHON_3_12,
      handler: 'index.lambda_handler',
      code: lambda.Code.fromAsset(path.join(__dirname, '../../src/lambda/agentcore-proxy'), {
        bundling: {
          image: lambda.Runtime.PYTHON_3_12.bundlingImage,
          platform: 'linux/amd64',
          command: [
            'bash', '-c',
            'pip install --platform manylinux2014_x86_64 --only-binary=:all: --upgrade -r requirements.txt -t /asset-output && cp -au . /asset-output'
          ],
        },
      }),
      role: proxyLambdaRole,
      timeout: cdk.Duration.minutes(15),
      memorySize: 512,
      environment: {
        RUNTIME_ARN: orchestratorRuntime.agentRuntimeArn,
      },
      logGroup: new logs.LogGroup(this, 'OrchestratorProxyLogGroup', {
        logGroupName: '/aws/lambda/OrchestratorProxy',
        retention: logs.RetentionDays.TWO_WEEKS,
        removalPolicy: cdk.RemovalPolicy.DESTROY,
      }),
    });

    // Grant proxy Lambda permission to invoke AgentCore Runtime
    // Use wildcard to include runtime endpoints (ARN includes /runtime-endpoint/DEFAULT suffix)
    orchestratorProxyLambda.addToRolePolicy(new iam.PolicyStatement({
      effect: iam.Effect.ALLOW,
      actions: ['bedrock-agentcore:InvokeAgentRuntime'],
      resources: [`${orchestratorRuntime.agentRuntimeArn}*`],
    }));

    // =============================================
    // Proxy Lambdas for API Gateway Integration
    // =============================================

    // Reasoning Proxy Lambda
    const reasoningProxyRole = new iam.Role(this, 'ReasoningProxyRole', {
      assumedBy: new iam.ServicePrincipal('lambda.amazonaws.com'),
      managedPolicies: [
        iam.ManagedPolicy.fromAwsManagedPolicyName('service-role/AWSLambdaBasicExecutionRole'),
      ],
    });

    const reasoningProxyLambda = new lambda.Function(this, 'ReasoningProxy', {
      runtime: lambda.Runtime.PYTHON_3_12,
      handler: 'index.lambda_handler',
      code: lambda.Code.fromAsset(path.join(__dirname, '../../src/lambda/agentcore-proxy'), {
        bundling: {
          image: lambda.Runtime.PYTHON_3_12.bundlingImage,
          platform: 'linux/amd64',
          command: [
            'bash', '-c',
            'pip install --platform manylinux2014_x86_64 --only-binary=:all: --upgrade -r requirements.txt -t /asset-output && cp -au . /asset-output'
          ],
        },
      }),
      role: reasoningProxyRole,
      timeout: cdk.Duration.minutes(15),
      memorySize: 512,
      environment: {
        RUNTIME_ARN: reasoningRuntime.agentRuntimeArn,
      },
      logGroup: new logs.LogGroup(this, 'ReasoningProxyLogGroup', {
        logGroupName: '/aws/lambda/ReasoningProxy',
        retention: logs.RetentionDays.TWO_WEEKS,
        removalPolicy: cdk.RemovalPolicy.DESTROY,
      }),
    });

    reasoningProxyLambda.addToRolePolicy(new iam.PolicyStatement({
      effect: iam.Effect.ALLOW,
      actions: ['bedrock-agentcore:InvokeAgentRuntime'],
      resources: [`${reasoningRuntime.agentRuntimeArn}*`],
    }));

    // Vector Proxy Lambda
    const vectorProxyRole = new iam.Role(this, 'VectorProxyRole', {
      assumedBy: new iam.ServicePrincipal('lambda.amazonaws.com'),
      managedPolicies: [
        iam.ManagedPolicy.fromAwsManagedPolicyName('service-role/AWSLambdaBasicExecutionRole'),
      ],
    });

    const vectorProxyLambda = new lambda.Function(this, 'VectorProxy', {
      runtime: lambda.Runtime.PYTHON_3_12,
      handler: 'index.lambda_handler',
      code: lambda.Code.fromAsset(path.join(__dirname, '../../src/lambda/agentcore-proxy'), {
        bundling: {
          image: lambda.Runtime.PYTHON_3_12.bundlingImage,
          platform: 'linux/amd64',
          command: [
            'bash', '-c',
            'pip install --platform manylinux2014_x86_64 --only-binary=:all: --upgrade -r requirements.txt -t /asset-output && cp -au . /asset-output'
          ],
        },
      }),
      role: vectorProxyRole,
      timeout: cdk.Duration.minutes(15),
      memorySize: 512,
      environment: {
        RUNTIME_ARN: vectorRuntime.agentRuntimeArn,
      },
      logGroup: new logs.LogGroup(this, 'VectorProxyLogGroup', {
        logGroupName: '/aws/lambda/VectorProxy',
        retention: logs.RetentionDays.TWO_WEEKS,
        removalPolicy: cdk.RemovalPolicy.DESTROY,
      }),
    });

    vectorProxyLambda.addToRolePolicy(new iam.PolicyStatement({
      effect: iam.Effect.ALLOW,
      actions: ['bedrock-agentcore:InvokeAgentRuntime'],
      resources: [`${vectorRuntime.agentRuntimeArn}*`],
    }));

    // Bedrock Proxy Lambda
    const bedrockProxyRole = new iam.Role(this, 'BedrockProxyRole', {
      assumedBy: new iam.ServicePrincipal('lambda.amazonaws.com'),
      managedPolicies: [
        iam.ManagedPolicy.fromAwsManagedPolicyName('service-role/AWSLambdaBasicExecutionRole'),
      ],
    });

    const bedrockProxyLambda = new lambda.Function(this, 'BedrockProxy', {
      runtime: lambda.Runtime.PYTHON_3_12,
      handler: 'index.lambda_handler',
      code: lambda.Code.fromAsset(path.join(__dirname, '../../src/lambda/agentcore-proxy'), {
        bundling: {
          image: lambda.Runtime.PYTHON_3_12.bundlingImage,
          platform: 'linux/amd64',
          command: [
            'bash', '-c',
            'pip install --platform manylinux2014_x86_64 --only-binary=:all: --upgrade -r requirements.txt -t /asset-output && cp -au . /asset-output'
          ],
        },
      }),
      role: bedrockProxyRole,
      timeout: cdk.Duration.minutes(15),
      memorySize: 512,
      environment: {
        RUNTIME_ARN: bedrockIntegrationRuntime.agentRuntimeArn,
      },
      logGroup: new logs.LogGroup(this, 'BedrockProxyLogGroup', {
        logGroupName: '/aws/lambda/BedrockProxy',
        retention: logs.RetentionDays.TWO_WEEKS,
        removalPolicy: cdk.RemovalPolicy.DESTROY,
      }),
    });

    bedrockProxyLambda.addToRolePolicy(new iam.PolicyStatement({
      effect: iam.Effect.ALLOW,
      actions: ['bedrock-agentcore:InvokeAgentRuntime'],
      resources: [`${bedrockIntegrationRuntime.agentRuntimeArn}*`],
    }));

    const orchestratorStarterLambda = createLambda('OrchestratorStarter', 'orchestrator-starter', lambda.Runtime.PYTHON_3_12, 1, 512, { EXECUTIONS_TABLE: executionsTable.tableName, STATE_MACHINE_ARN: '' });
    const statusLambda = createLambda('Status', 'execution-status', lambda.Runtime.PYTHON_3_12, 1, 512, { EXECUTIONS_TABLE: executionsTable.tableName });
    const webhookLambda = createLambda('Webhook', 'webhook-notifier', lambda.Runtime.PYTHON_3_12, 1, 256, { EXECUTIONS_TABLE: executionsTable.tableName });
    
    // Step Functions event-driven lambdas
    const executionControlLambda = createLambda('ExecutionControl', 'execution-control', lambda.Runtime.PYTHON_3_12, 1, 256, { LOCKS_TABLE_NAME: executionLocksTable.tableName });
    const eventBatchingLambda = createLambda('EventBatching', 'event-batching', lambda.Runtime.PYTHON_3_12, 1, 512, { DATA_BUCKET: dataBucket.bucketName });
    const documentOrchestratorLambda = createLambda('DocumentOrchestrator', 'document-orchestrator', lambda.Runtime.PYTHON_3_12, 15, 2048, { ...baseEnv, VECTOR_LAMBDA_ARN: '', REASONING_LAMBDA_ARN: '' });
    
    // Schema management lambdas
    const schemaImpactAnalyzerLambda = createLambda('SchemaImpactAnalyzer', 'schema-impact-analyzer', lambda.Runtime.PYTHON_3_12, 5, 1024, {
      PROPOSALS_TABLE: schemaChangeProposalsTable.tableName,
      VERSIONS_TABLE: neptuneSchemaVersionsTable.tableName,
      SNAPSHOTS_BUCKET: schemaSnapshotsBucket.bucketName,
      NEPTUNE_ENDPOINT: neptuneCluster.clusterEndpoint.socketAddress,
      EVENT_BUS_NAME: 'default',
    });
    const schemaChangeDetectorLambda = createLambda('SchemaChangeDetector', 'schema-change-detector', lambda.Runtime.PYTHON_3_12, 5, 512, {
      GLUE_SNAPSHOTS_TABLE: glueSchemaSnapshotsTable.tableName,
      PROPOSALS_TABLE: schemaChangeProposalsTable.tableName,
      AUDIT_LOG_TABLE: schemaChangeAuditLogTable.tableName,
      CONFIG_BUCKET: schemaSnapshotsBucket.bucketName,
      SNS_TOPIC_ARN: schemaChangeTopic.topicArn,
      EVENT_BUS_NAME: 'default',
    });
    const neptuneSchemaUpdaterLambda = createLambda('NeptuneSchemaUpdater', 'neptune-schema-updater', lambda.Runtime.PYTHON_3_12, 15, 1024, {
      VERSIONS_TABLE: neptuneSchemaVersionsTable.tableName,
      AUDIT_LOG_TABLE: schemaChangeAuditLogTable.tableName,
      SNAPSHOTS_BUCKET: schemaSnapshotsBucket.bucketName,
      NEPTUNE_ENDPOINT: neptuneCluster.clusterEndpoint.socketAddress,
      SNS_TOPIC_ARN: schemaChangeTopic.topicArn,
      CONFIG_BUCKET: schemaSnapshotsBucket.bucketName,
    });
    const rollbackManagerLambda = createLambda('RollbackManager', 'rollback-manager', lambda.Runtime.PYTHON_3_12, 15, 1024, {
      VERSIONS_TABLE: neptuneSchemaVersionsTable.tableName,
      AUDIT_LOG_TABLE: schemaChangeAuditLogTable.tableName,
      SNAPSHOTS_BUCKET: schemaSnapshotsBucket.bucketName,
      NEPTUNE_ENDPOINT: neptuneCluster.clusterEndpoint.socketAddress,
      SNS_TOPIC_ARN: schemaChangeTopic.topicArn,
    });
    const approvalApiLambda = new lambda.Function(this, 'ApprovalAPI', {
      runtime: lambda.Runtime.PYTHON_3_12,
      handler: 'index.lambda_handler',
      code: lambda.Code.fromAsset('../src/lambda/approval-api', {
        bundling: {
          image: lambda.Runtime.PYTHON_3_12.bundlingImage,
          command: ['bash', '-c', 'pip install -r requirements.txt -t /asset-output && cp -au . /asset-output'],
        },
      }),
      role: lambdaRole,
      timeout: cdk.Duration.seconds(30),
      memorySize: 512,
      environment: {
        PROPOSALS_TABLE: schemaChangeProposalsTable.tableName,
        VERSIONS_TABLE: neptuneSchemaVersionsTable.tableName,
        AUDIT_LOG_TABLE: schemaChangeAuditLogTable.tableName,
        SNAPSHOTS_BUCKET: schemaSnapshotsBucket.bucketName,
        EVENT_BUS_NAME: 'default',
      },
      logGroup: new logs.LogGroup(this, 'ApprovalAPILogGroup', {
        logGroupName: '/aws/lambda/ApprovalAPI',
        retention: logs.RetentionDays.TWO_WEEKS,
        removalPolicy: cdk.RemovalPolicy.DESTROY,
      }),
    });

    documentOrchestratorLambda.addEnvironment('VECTOR_RUNTIME_ARN', vectorRuntime.agentRuntimeArn);
    documentOrchestratorLambda.addEnvironment('REASONING_RUNTIME_ARN', reasoningRuntime.agentRuntimeArn);
    documentOrchestratorLambda.addToRolePolicy(new iam.PolicyStatement({
      effect: iam.Effect.ALLOW,
      actions: ['bedrock-agentcore:InvokeAgentRuntime'],
      resources: [
        `${vectorRuntime.agentRuntimeArn}*`,
        `${reasoningRuntime.agentRuntimeArn}*`,
      ],
    }));

    // =============================================
    // Jump Host for Neptune/OpenSearch Access
    // =============================================
    const jumpHostRole = new iam.Role(this, 'JumpHostRole', {
      assumedBy: new iam.ServicePrincipal('ec2.amazonaws.com'),
      managedPolicies: [
        iam.ManagedPolicy.fromAwsManagedPolicyName('AmazonSSMManagedInstanceCore'),
        iam.ManagedPolicy.fromAwsManagedPolicyName('AmazonRDSDataFullAccess'),
        iam.ManagedPolicy.fromAwsManagedPolicyName('AmazonS3ReadOnlyAccess'),
      ],
    });

    jumpHostRole.addToPolicy(new iam.PolicyStatement({
      actions: ['cloudformation:DescribeStacks', 'secretsmanager:GetSecretValue', 'es:*', 'bedrock:*'],
      resources: ['*'],
    }));

    if (rdsCluster.secret) rdsCluster.secret.grantRead(jumpHostRole);
    dataBucket.grantRead(jumpHostRole);

    const userData = ec2.UserData.forLinux();
    userData.addCommands(
      'yum update -y',
      'yum install -y python3-pip',
      'pip3 install boto3 gremlinpython --user',
    );

    const jumpHost = new ec2.Instance(this, 'JumpHost', {
      vpc,
      vpcSubnets: { subnetType: ec2.SubnetType.PRIVATE_WITH_EGRESS },
      instanceType: ec2.InstanceType.of(ec2.InstanceClass.T3, ec2.InstanceSize.SMALL),
      machineImage: ec2.MachineImage.latestAmazonLinux2023({ cpuType: ec2.AmazonLinuxCpuType.X86_64 }),
      securityGroup: lambdaSecurityGroup,
      role: jumpHostRole,
      userData,
      ssmSessionPermissions: true,
    });

    // =============================================
    // UI Instance - Security Group and IAM Role
    // =============================================
    const uiSecurityGroup = new ec2.SecurityGroup(this, 'UISecurityGroup', {
      vpc,
      description: 'Security group for UI server',
      allowAllOutbound: true,
    });
    uiSecurityGroup.addIngressRule(ec2.Peer.ipv4(vpc.vpcCidrBlock), ec2.Port.tcp(80), 'Allow HTTP from VPC');

    const uiRole = new iam.Role(this, 'UIInstanceRole', {
      assumedBy: new iam.ServicePrincipal('ec2.amazonaws.com'),
      managedPolicies: [iam.ManagedPolicy.fromAwsManagedPolicyName('AmazonSSMManagedInstanceCore')],
    });
    // Grant permission to invoke all API Gateway endpoints with IAM auth
    // Using wildcard for API ID - will be constrained later after API is created
    uiRole.addToPolicy(new iam.PolicyStatement({
      actions: ['execute-api:Invoke'],
      resources: [
        `arn:aws:execute-api:${this.region}:${this.account}:*/*/*/*`,
      ],
    }));
    uiRole.addToPolicy(new iam.PolicyStatement({
      actions: ['s3:GetObject', 's3:ListBucket'],
      resources: [dataBucket.bucketArn, `${dataBucket.bucketArn}/*`],
    }));

    // =============================================
    // Step Functions
    // =============================================
    const passExecutionId = new stepfunctions.Pass(this, 'PassExecutionId', {
      parameters: {
        'execution_id.$': '$.execution_id',
        'query.$': '$.query',
        'callback_url.$': '$.callback_url',
      },
    });

    const invokeOrchestrator = new tasks.LambdaInvoke(this, 'InvokeOrchestrator', {
      lambdaFunction: orchestratorProxyLambda,
      payload: stepfunctions.TaskInput.fromObject({
        'query.$': '$.query',
        'execution_id.$': '$.execution_id',
        'callback_url.$': '$.callback_url',
      }),
      resultPath: '$.orchestratorResult',
    });

    const checkCallbackUrl = new stepfunctions.Choice(this, 'CheckCallbackUrl')
      .when(
        stepfunctions.Condition.isPresent('$.callback_url'),
        new tasks.LambdaInvoke(this, 'SendWebhookNotification', {
          lambdaFunction: webhookLambda,
          payload: stepfunctions.TaskInput.fromObject({
            'execution_id.$': '$.execution_id',
            'callback_url.$': '$.callback_url',
          }),
          resultPath: '$.webhookResult',
        })
      )
      .otherwise(new stepfunctions.Succeed(this, 'CompletedWithoutWebhook'));

    const definition = passExecutionId.next(invokeOrchestrator).next(checkCallbackUrl);

    const stateMachine = new stepfunctions.StateMachine(this, 'StateMachine', {
      definitionBody: stepfunctions.DefinitionBody.fromChainable(definition),
      timeout: cdk.Duration.minutes(30),
      logs: {
        destination: new logs.LogGroup(this, 'StateMachineLogGroup', {
          logGroupName: '/aws/stepfunctions/semantic-orchestrator',
          retention: logs.RetentionDays.TWO_WEEKS,
          removalPolicy: cdk.RemovalPolicy.DESTROY,
        }),
        level: stepfunctions.LogLevel.ALL,
      },
    });
    
    orchestratorStarterLambda.addEnvironment('STATE_MACHINE_ARN', stateMachine.stateMachineArn);
    
    // Data processing state machine for event-driven document processing
    const stateMachineDefinitionPath = path.join(__dirname, '../step-functions/data-processing-workflow.asl.json');
    let stateMachineDefinition = fs.readFileSync(stateMachineDefinitionPath, 'utf8');
    stateMachineDefinition = stateMachineDefinition
      .replace(/\$\{ExecutionControlFunctionArn\}/g, executionControlLambda.functionArn)
      .replace(/\$\{EventBatchingFunctionArn\}/g, eventBatchingLambda.functionArn)
      .replace(/\$\{DocumentOrchestratorFunctionArn\}/g, documentOrchestratorLambda.functionArn)
      .replace(/\$\{MetadataTableName\}/g, metadataTable.tableName);

    const dataProcessingStateMachine = new stepfunctions.StateMachine(this, 'DataProcessingStateMachine', {
      stateMachineName: 'SemanticLayerDataProcessing',
      definitionBody: stepfunctions.DefinitionBody.fromString(stateMachineDefinition),
      timeout: cdk.Duration.minutes(30),
      tracingEnabled: true,
      logs: {
        destination: new logs.LogGroup(this, 'DataProcessingStateMachineLogGroup', {
          logGroupName: '/aws/vendedlogs/states/semantic-data-processing',
          retention: logs.RetentionDays.TWO_WEEKS,
          removalPolicy: cdk.RemovalPolicy.DESTROY,
        }),
        level: stepfunctions.LogLevel.ALL,
        includeExecutionData: true,
      },
    });
    
    executionControlLambda.grantInvoke(dataProcessingStateMachine);
    eventBatchingLambda.grantInvoke(dataProcessingStateMachine);
    documentOrchestratorLambda.grantInvoke(dataProcessingStateMachine);
    metadataTable.grantReadWriteData(dataProcessingStateMachine);
    
    // EventBridge rule for S3 events
    const s3EventRule = new events.Rule(this, 'S3ObjectCreatedRule', {
      ruleName: 'semantic-layer-s3-events',
      description: 'Triggers Step Functions workflow when objects are created in S3',
      eventPattern: {
        source: ['aws.s3'],
        detailType: ['Object Created'],
        detail: {
          bucket: { name: [dataBucket.bucketName] },
          object: { key: [{ prefix: 'unstructured/' }] },
        },
      },
    });
    s3EventRule.addTarget(new targets.SfnStateMachine(dataProcessingStateMachine, {
      input: events.RuleTargetInput.fromEventPath('$.detail'),
      retryAttempts: 2,
      maxEventAge: cdk.Duration.hours(1),
    }));
    
    // EventBridge rules for schema change automation
    new events.Rule(this, 'GlueCrawlerCompletionRule', {
      description: 'Trigger Schema Change Detector when Glue Crawler completes',
      eventPattern: {
        source: ['aws.glue'],
        detailType: ['Glue Crawler State Change'],
        detail: { state: ['Succeeded'] },
      },
      targets: [new targets.LambdaFunction(schemaChangeDetectorLambda)],
    });
    new events.Rule(this, 'SafeChangesRule', {
      description: 'Auto-apply safe additive schema changes',
      eventPattern: {
        source: ['schema-change-detector'],
        detailType: ['schema.change.safe'],
      },
      targets: [new targets.LambdaFunction(neptuneSchemaUpdaterLambda)],
    });
    new events.Rule(this, 'DestructiveChangesRule', {
      description: 'Analyze impact of destructive schema changes',
      eventPattern: {
        source: ['schema-change-detector'],
        detailType: ['schema.change.destructive'],
      },
      targets: [new targets.LambdaFunction(schemaImpactAnalyzerLambda)],
    });
    new events.Rule(this, 'ApprovedChangesRule', {
      description: 'Apply approved schema changes to Neptune',
      eventPattern: {
        source: ['approval-api', 'schema-impact-analyzer'],
        detailType: ['schema.change.approved'],
      },
      targets: [new targets.LambdaFunction(neptuneSchemaUpdaterLambda)],
    });

    // =============================================
    // API Gateway
    // =============================================
    const api = new apigateway.RestApi(this, 'API', {
      restApiName: 'Semantic Layer API',
      defaultCorsPreflightOptions: {
        allowOrigins: apigateway.Cors.ALL_ORIGINS,
        allowMethods: apigateway.Cors.ALL_METHODS,
        allowHeaders: ['Content-Type', 'X-Amz-Date', 'Authorization', 'X-Api-Key'],
      },
    });

    // IAM authorization configuration for all methods
    const methodOptions: apigateway.MethodOptions = {
      authorizationType: apigateway.AuthorizationType.IAM,
    };

    const v2 = api.root.addResource('v2');
    const discoverV2 = v2.addResource('discover');
    discoverV2.addMethod('GET', new apigateway.LambdaIntegration(discoveryLambda), methodOptions);
    discoverV2.addMethod('POST', new apigateway.LambdaIntegration(discoveryLambda), methodOptions);
    const ontology = v2.addResource('ontology');
    ontology.addMethod('GET', new apigateway.LambdaIntegration(discoveryLambda), methodOptions);
    ontology.addMethod('POST', new apigateway.LambdaIntegration(discoveryLambda), methodOptions);
    const ingest = v2.addResource('ingest');
    ingest.addMethod('POST', new apigateway.LambdaIntegration(ingestionLambda), methodOptions);
    const documents = v2.addResource('documents');
    documents.addMethod('GET', new apigateway.LambdaIntegration(documentProcessingLambda), methodOptions);
    documents.addMethod('POST', new apigateway.LambdaIntegration(documentProcessingLambda), methodOptions);

    const v3 = api.root.addResource('v3');
    v3.addResource('query').addMethod('POST', new apigateway.LambdaIntegration(bedrockProxyLambda), methodOptions);
    v3.addResource('embeddings').addMethod('POST', new apigateway.LambdaIntegration(vectorProxyLambda), methodOptions);
    v3.addResource('reasoning').addMethod('POST', new apigateway.LambdaIntegration(reasoningProxyLambda), methodOptions);
    v3.addResource('agents').addMethod('POST', new apigateway.LambdaIntegration(mcpAgentsLambda), methodOptions);
    const orchestrate = v3.addResource('orchestrate');
    orchestrate.addMethod('POST', new apigateway.LambdaIntegration(orchestratorProxyLambda), methodOptions);
    const orchestrateStart = orchestrate.addResource('start');
    orchestrateStart.addMethod('POST', new apigateway.LambdaIntegration(orchestratorStarterLambda), methodOptions);
    const orchestrateStatus = orchestrate.addResource('status').addResource('{execution_id}');
    orchestrateStatus.addMethod('GET', new apigateway.LambdaIntegration(statusLambda), methodOptions);
    const orchestrateResult = orchestrate.addResource('result').addResource('{execution_id}');
    orchestrateResult.addMethod('GET', new apigateway.LambdaIntegration(statusLambda), methodOptions);
    const statusResource = v3.addResource('status').addResource('{execution_id}');
    statusResource.addMethod('GET', new apigateway.LambdaIntegration(statusLambda), methodOptions);

    // Schema management endpoints
    const schema = v3.addResource('schema');
    const proposals = schema.addResource('proposals');
    proposals.addMethod('GET', new apigateway.LambdaIntegration(approvalApiLambda), methodOptions);
    const proposalId = proposals.addResource('{id}');
    proposalId.addMethod('GET', new apigateway.LambdaIntegration(approvalApiLambda), methodOptions);
    proposalId.addResource('approve').addMethod('POST', new apigateway.LambdaIntegration(approvalApiLambda), methodOptions);
    proposalId.addResource('reject').addMethod('POST', new apigateway.LambdaIntegration(approvalApiLambda), methodOptions);
    schema.addResource('versions').addMethod('GET', new apigateway.LambdaIntegration(approvalApiLambda), methodOptions);
    schema.addResource('rollback').addResource('{version}').addMethod('POST', new apigateway.LambdaIntegration(approvalApiLambda), methodOptions);

    // Discovery endpoints (Phase 2-4)
    const discoverV3 = v3.addResource('discover');
    discoverV3.addResource('schema').addMethod('POST', new apigateway.LambdaIntegration(schemaDiscoveryProxyLambda), methodOptions);
    discoverV3.addResource('entities').addMethod('POST', new apigateway.LambdaIntegration(entityDiscoveryProxyLambda), methodOptions);
    discoverV3.addResource('resolve').addMethod('POST', new apigateway.LambdaIntegration(entityResolutionProxyLambda), methodOptions);

    // =============================================
    // UI Instance - EC2 with Frontend and Proxy
    // =============================================
    const uiUserData = ec2.UserData.forLinux();
    uiUserData.addCommands(
      'yum update -y',
      'yum install -y nginx',

      '# Install Node.js 18',
      'curl -fsSL https://rpm.nodesource.com/setup_18.x | bash -',
      'yum install -y nodejs',

      '# Create application directory',
      'mkdir -p /opt/semantic-layer-ui/dist',
      'mkdir -p /opt/semantic-layer-ui/proxy-server',

      '# Setup nginx',
      'cat > /etc/nginx/nginx.conf << \'EOF\'',
      'user nginx;',
      'worker_processes auto;',
      'error_log /var/log/nginx/error.log;',
      'pid /run/nginx.pid;',
      '',
      'events {',
      '    worker_connections 1024;',
      '}',
      '',
      'http {',
      '    log_format main \'$remote_addr - $remote_user [$time_local] "$request" \'',
      '                    \'$status $body_bytes_sent "$http_referer" \'',
      '                    \'"$http_user_agent" "$http_x_forwarded_for"\';',
      '',
      '    access_log /var/log/nginx/access.log main;',
      '',
      '    sendfile on;',
      '    tcp_nopush on;',
      '    tcp_nodelay on;',
      '    keepalive_timeout 65;',
      '    types_hash_max_size 4096;',
      '',
      '    include /etc/nginx/mime.types;',
      '    default_type application/octet-stream;',
      '',
      '    server {',
      '        listen 80;',
      '        server_name _;',
      '',
      '        root /opt/semantic-layer-ui/dist;',
      '        index index.html;',
      '',
      '        # Proxy API requests to the local proxy server',
      '        location /v2/ {',
      '            proxy_pass http://localhost:3001;',
      '            proxy_http_version 1.1;',
      '            proxy_set_header Host $host;',
      '            proxy_set_header X-Real-IP $remote_addr;',
      '            proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;',
      '            proxy_read_timeout 300s;',
      '            proxy_connect_timeout 75s;',
      '        }',
      '',
      '        location /v3/ {',
      '            proxy_pass http://localhost:3001;',
      '            proxy_http_version 1.1;',
      '            proxy_set_header Host $host;',
      '            proxy_set_header X-Real-IP $remote_addr;',
      '            proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;',
      '            proxy_read_timeout 300s;',
      '            proxy_connect_timeout 75s;',
      '        }',
      '',
      '        # Serve static assets',
      '        location /assets/ {',
      '            expires 1y;',
      '            add_header Cache-Control "public, immutable";',
      '            try_files $uri =404;',
      '        }',
      '',
      '        # Explicitly serve index.html for the root',
      '        location = / {',
      '            try_files /index.html =404;',
      '        }',
      '',
      '        # For all other paths, try the file, then fall back to index.html',
      '        location / {',
      '            try_files $uri $uri/ @spa_fallback;',
      '        }',
      '',
      '        # Named location for SPA fallback',
      '        location @spa_fallback {',
      '            rewrite ^ /index.html break;',
      '        }',
      '    }',
      '}',
      'EOF',

      '# Create proxy server files',
      'cat > /opt/semantic-layer-ui/proxy-server/server.js << \'PROXYEOF\'',
      fs.readFileSync(path.join(__dirname, '../../frontend/proxy-server/server.js'), 'utf8'),
      'PROXYEOF',

      'cat > /opt/semantic-layer-ui/proxy-server/package.json << \'PKGEOF\'',
      fs.readFileSync(path.join(__dirname, '../../frontend/proxy-server/package.json'), 'utf8'),
      'PKGEOF',

      'chmod +x /opt/semantic-layer-ui/proxy-server/server.js',

      '# Create systemd service for proxy',
      'cat > /etc/systemd/system/semantic-layer-proxy.service << \'SERVICEEOF\'',
      '[Unit]',
      'Description=Semantic Layer API Proxy Server',
      'After=network.target',
      '',
      '[Service]',
      'Type=simple',
      'User=ec2-user',
      'WorkingDirectory=/opt/semantic-layer-ui/proxy-server',
      'Environment="NODE_ENV=production"',
      'Environment="PORT=3001"',
      'Environment="API_GATEWAY_URL=__API_GATEWAY_URL__"',
      'Environment="AWS_REGION=__AWS_REGION__"',
      'ExecStart=/usr/bin/node server.js',
      'Restart=on-failure',
      'RestartSec=10s',
      'StandardOutput=journal',
      'StandardError=journal',
      'SyslogIdentifier=semantic-proxy',
      '',
      '[Install]',
      'WantedBy=multi-user.target',
      'SERVICEEOF',

      `# Configure proxy with actual API Gateway URL`,
      `sed -i 's|__API_GATEWAY_URL__|${api.url}|g' /etc/systemd/system/semantic-layer-proxy.service`,
      `sed -i 's|__AWS_REGION__|${this.region}|g' /etc/systemd/system/semantic-layer-proxy.service`,

      '# Install proxy dependencies',
      'cd /opt/semantic-layer-ui/proxy-server',
      'npm install --production',

      '# Enable and start services',
      'systemctl daemon-reload',
      'systemctl enable semantic-layer-proxy',
      'systemctl start semantic-layer-proxy',
      'systemctl enable nginx',
      'systemctl start nginx',

      '# Wait for services to start',
      'sleep 5',

      '# Verify services are running',
      'systemctl status semantic-layer-proxy --no-pager || true',
      'systemctl status nginx --no-pager || true',
    );

    const uiInstance = new ec2.Instance(this, 'UIInstance', {
      vpc,
      vpcSubnets: { subnetType: ec2.SubnetType.PRIVATE_WITH_EGRESS },
      instanceType: ec2.InstanceType.of(ec2.InstanceClass.T3, ec2.InstanceSize.SMALL),
      machineImage: ec2.MachineImage.latestAmazonLinux2023({ cpuType: ec2.AmazonLinuxCpuType.X86_64 }),
      securityGroup: uiSecurityGroup,
      role: uiRole,
      userData: uiUserData,
      ssmSessionPermissions: true,
    });

    // =============================================
    // Outputs
    // =============================================
    new cdk.CfnOutput(this, 'VpcId', { value: vpc.vpcId });
    new cdk.CfnOutput(this, 'RdsEndpoint', { value: rdsCluster.clusterEndpoint.hostname });
    new cdk.CfnOutput(this, 'RdsClusterArn', { value: rdsCluster.clusterArn });
    new cdk.CfnOutput(this, 'NeptuneEndpoint', { value: neptuneCluster.clusterEndpoint.socketAddress });
    new cdk.CfnOutput(this, 'OpenSearchEndpoint', { value: openSearchDomain.domainEndpoint });
    new cdk.CfnOutput(this, 'ApiUrl', { value: api.url });
    new cdk.CfnOutput(this, 'DataBucketName', { value: dataBucket.bucketName });
    new cdk.CfnOutput(this, 'RdsSecretArn', { value: rdsCluster.secret?.secretArn || '' });
    new cdk.CfnOutput(this, 'JumpHostInstanceId', { value: jumpHost.instanceId });
    new cdk.CfnOutput(this, 'GlueCrawlerName', { value: glueCrawler.name || crawlerName });
    new cdk.CfnOutput(this, 'SchemaChangeTopicArn', { value: schemaChangeTopic.topicArn });
    new cdk.CfnOutput(this, 'StateMachineArn', { value: stateMachine.stateMachineArn });
    new cdk.CfnOutput(this, 'DataProcessingStateMachineArn', { value: dataProcessingStateMachine.stateMachineArn });
    new cdk.CfnOutput(this, 'ExecutionLocksTableName', { value: executionLocksTable.tableName });
    new cdk.CfnOutput(this, 'ProcessingMetadataTableName', { value: metadataTable.tableName });
    new cdk.CfnOutput(this, 'VectorBucketName', { value: vectorBucket.bucketName });
    new cdk.CfnOutput(this, 'SchemaSnapshotsBucketName', { value: schemaSnapshotsBucket.bucketName });
    new cdk.CfnOutput(this, 'RedisEndpoint', { value: redisCluster.attrRedisEndpointAddress });
    new cdk.CfnOutput(this, 'NeptuneBulkLoadRoleArn', { value: neptuneBulkLoadRole.roleArn });
    new cdk.CfnOutput(this, 'DiscoveryEndpoint', { value: `${api.url}v2/discover` });
    new cdk.CfnOutput(this, 'OntologyEndpoint', { value: `${api.url}v2/ontology` });
    new cdk.CfnOutput(this, 'DocumentsEndpoint', { value: `${api.url}v2/documents` });
    new cdk.CfnOutput(this, 'QueryEndpoint', { value: `${api.url}v3/query` });
    new cdk.CfnOutput(this, 'EmbeddingsEndpoint', { value: `${api.url}v3/embeddings` });
    new cdk.CfnOutput(this, 'ReasoningEndpoint', { value: `${api.url}v3/reasoning` });
    new cdk.CfnOutput(this, 'AgentsEndpoint', { value: `${api.url}v3/agents` });
    new cdk.CfnOutput(this, 'OrchestratorEndpoint', { value: `${api.url}v3/orchestrate` });
    new cdk.CfnOutput(this, 'SchemaProposalsEndpoint', { value: `${api.url}v3/schema/proposals` });
    new cdk.CfnOutput(this, 'SchemaVersionsEndpoint', { value: `${api.url}v3/schema/versions` });

    // Discovery endpoints (Phase 2-4)
    new cdk.CfnOutput(this, 'SchemaDiscoveryEndpoint', { value: `${api.url}v3/discover/schema`, description: 'Schema Discovery API endpoint' });
    new cdk.CfnOutput(this, 'EntityDiscoveryEndpoint', { value: `${api.url}v3/discover/entities`, description: 'Entity Discovery API endpoint' });
    new cdk.CfnOutput(this, 'EntityResolutionEndpoint', { value: `${api.url}v3/discover/resolve`, description: 'Entity Resolution API endpoint' });
    new cdk.CfnOutput(this, 'SchemaDiscoveryRuntimeArn', { value: schemaDiscoveryRuntime.agentRuntimeArn, description: 'Schema Discovery AgentCore Runtime ARN' });
    new cdk.CfnOutput(this, 'EntityDiscoveryRuntimeArn', { value: entityDiscoveryRuntime.agentRuntimeArn, description: 'Entity Discovery AgentCore Runtime ARN' });
    new cdk.CfnOutput(this, 'EntityResolutionRuntimeArn', { value: entityResolutionRuntime.agentRuntimeArn, description: 'Entity Resolution AgentCore Runtime ARN' });

    new cdk.CfnOutput(this, 'UIInstanceId', { value: uiInstance.instanceId, description: 'EC2 instance ID for UI server' });
    new cdk.CfnOutput(this, 'UIUrl', { value: `http://${uiInstance.instancePrivateIp}`, description: 'UI URL (accessible only from within VPC)' });
    new cdk.CfnOutput(this, 'ApiGatewayUrl', { value: api.url, description: 'API Gateway URL for frontend' });

    // Grant permissions after all resources created to avoid circular dependencies
    dataBucket.grantRead(uiRole);
    dataBucket.grantReadWrite(lambdaRole);
    vectorBucket.grantReadWrite(lambdaRole);
    schemaSnapshotsBucket.grantReadWrite(lambdaRole);
    executionsTable.grantReadWriteData(lambdaRole);
    executionLocksTable.grantReadWriteData(lambdaRole);
    metadataTable.grantReadWriteData(lambdaRole);
    glueSchemaSnapshotsTable.grantReadWriteData(lambdaRole);
    schemaChangeProposalsTable.grantReadWriteData(lambdaRole);
    neptuneSchemaVersionsTable.grantReadWriteData(lambdaRole);
    schemaChangeAuditLogTable.grantReadWriteData(lambdaRole);
    if (rdsCluster.secret) rdsCluster.secret.grantRead(lambdaRole);
  }
}
