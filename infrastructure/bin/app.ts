#!/usr/bin/env node
import { App, Tags } from "aws-cdk-lib";
import { RouteRiskCopilotStack } from "../lib/route-risk-copilot-stack.js";

const app = new App();

const stack = new RouteRiskCopilotStack(app, "RouteRiskCopilot", {
  env: {
    account: process.env.CDK_DEFAULT_ACCOUNT,
    region: process.env.CDK_DEFAULT_REGION ?? "us-east-2",
  },
  description: "RouteRisk Copilot — Phase 1: HTTP API GET /health",
});

Tags.of(stack).add("project", "route-risk-copilot");
Tags.of(stack).add("hackathon", "codigo-facilito-aws-2026");