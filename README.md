# Amazon Connect AI agent: conversational IVR with email OTP caller authentication

A working **Amazon Connect AI agent** (Amazon Q in Connect) that answers the phone, verifies the caller with an **email one-time passcode (OTP)**, offers a spoken or keypad service menu, and transfers the caller to the right queue. The human agent sees a **screen pop in the Amazon Connect agent workspace** with the verification result, the customer profile and the AI summary.

- **Native Connect AI agent** (orchestrator type) with a custom voice prompt
- **Flow modules as MCP tools**: `SendOtp` and `VerifyOtp` call your existing OTP Lambdas unchanged
- **Conversational IVR**: callers can say *or* type the code and the menu choice
- **Caller authentication** before transfer, with attempts, expiry and lockout enforced by the backend
- **Agent workspace screen pop**: verified badge, name, email, phone, account number, intent, sentiment
- **One deploy script**, idempotent, plus a cleanup script

![Architecture](docs/architecture.png)

This repo builds on the email OTP backend in [amazon-connect-email-otp](https://github.com/SarojKumarJena/amazon-connect-email-otp) (GenerateOtp / VerifyOtp Lambdas, DynamoDB, SES, Secrets Manager). Deploy that first.

Full walkthrough: [Amazon Connect AI agent with OTP verification](https://kloudmint.com/blog/amazon-connect-ai-agent-otp-conversational-ivr/) · Video: [YouTube](https://youtu.be/cvPZtZWavZw)

**Series:** Part 1 (this repo): OTP verification · [Part 2: knowledge base answers](https://github.com/SarojKumarJena/amazon-connect-ai-agent-knowledge-base) · Part 3: self-service (coming next)

## How a call works

![Call sequence](docs/call-sequence.png)

1. The inbound flow plays a welcome, starts an AI agent session and hands the call to a Conversational AI bot (Amazon Lex with the AI agent intent).
2. The AI agent asks for consent and calls the **SendOtp** tool. The flow module invokes `GenerateOtp` with the caller's number; the caller gets a 6-digit code by email.
3. The caller says or types the code. The AI agent normalises it to 6 digits and calls **VerifyOtp**.
4. Once verified, the AI agent offers the menu (renewal, claims, payments, update details, agent) or confirms the reason already given, then calls **Escalate** with `verificationStatus`, `menuSelection`, `customerIntent`, `sentiment`, `escalationReason`, `escalationSummary`.
5. The flow looks up the Customer Profile, saves everything as contact attributes, sets the `DefaultAgentUI` event hook and routes to the matching queue.
6. When the agent accepts, the screen-pop flow shows a Detail view with all of it.

## What is in the repo

| Path | What it is |
|---|---|
| `deploy.py` | Creates/updates queues, flow modules (tools), security profile, AI prompt, flows |
| `cleanup.py` | Deletes everything `deploy.py` created for a prefix |
| `ai-agent/orchestration-prompt.yaml` | The voice orchestration prompt (OTP rules, menu, escalation) |
| `ai-agent/escalate-tool.input-schema.json` | Input schema for the Escalate tool |
| `modules/*.settings.json` | Input/output schemas of the two flow modules |
| `flows/inbound-flow.template.json` | Inbound flow (Flow language) with placeholders |
| `flows/agent-view.template.json` | Agent screen-pop flow (Show view, Detail view) |
| `docs/` | Diagrams and the script that draws them |

## Prerequisites

- An Amazon Connect instance with **Customer Profiles** enabled and callers' profiles holding phone (E.164) and email
- The OTP backend from [amazon-connect-email-otp](https://github.com/SarojKumarJena/amazon-connect-email-otp) deployed in the same Region
- **AI agents enabled** on the instance: AWS console → Amazon Connect → your instance → **AI agents** → **Add domain**. An account allows 5 domains; reuse one or free a slot if you hit the limit
- AWS CloudShell (or Python 3.10+ with boto3 ≥ 1.40) and an admin login to the Connect admin website

## Deploy

### 1. Base resources (script)

```bash
git clone https://github.com/SarojKumarJena/amazon-connect-ai-agent-email-otp
cd amazon-connect-ai-agent-email-otp
python3 deploy.py base \
  --instance-id <INSTANCE_ID> --region us-west-2 \
  --generate-otp <GenerateOtp Lambda name> --verify-otp <VerifyOtp Lambda name> \
  --assistant-name <AI agent domain name>
```

Creates `<prefix>Renewals|Claims|Payments|CustomerService|General` queues, the `<prefix>SendOtp` and `<prefix>VerifyOtp` flow modules (enabled as tools, published), the `<prefix>ToolAccess` security profile, the `<prefix>Prompt` AI prompt, and adds the queues to **Basic Routing Profile** (`--routing-profile ''` to skip). Default prefix: `SecureLife-AiAgent-`.

### 2. AI agent (Connect admin website)

AI agent designer → **AI agents** → **Create AI agent**:

1. Type **Orchestration**, copy from **SelfServiceOrchestratorVoice**, name `<prefix>Orchestrator`.
2. **Security profiles**: select `<prefix>ToolAccess`.
3. **Tools**: remove **Retrieve** (unless you add a knowledge base). **Add tool** → namespace **Flow Modules** → `<prefix>SendOtp`, tool name **`SendOtp`**; repeat for `<prefix>VerifyOtp` as **`VerifyOtp`**. The prompt refers to these exact names.
4. Edit **Escalate** → paste `ai-agent/escalate-tool.input-schema.json` as the input schema.
5. **Prompts**: remove the system prompt, add `<prefix>Prompt` (latest version).
6. **Save** → **Publish**. Then under **Default AI Agent Configurations** set **Self Service** to this agent.

### 3. Conversational AI bot

Routing → Flows → **Conversational AI** → **Create**: name `<prefix>Bot`, add **English (US)**, switch on **Amazon Connect AI agent intent** (select your domain), **Build language**, **Create version**, then **Aliases → Create alias** on that version with **Enable for use in flow and flow modules** ticked.

### 4. Flows (script)

```bash
python3 deploy.py flows --instance-id <INSTANCE_ID> --region us-west-2 \
  --assistant-name <AI agent domain name> --phone-number +1XXXXXXXXXX
```

Creates `<prefix>AgentView` and `<prefix>InboundFlow` and points the phone number at the inbound flow.

### 5. Test

Open the **agent workspace** (`https://<alias>.my.connect.aws/agent-app-v2`), go Available, call the number from a phone that is on a customer profile, and say *"I want to renew my policy"*.

## Lessons learned (read this before you debug)

- **Empty caller turns** (AI says "Are you still there?"): the bot cut off the caller. The flow sets Lex session attributes for start timeout (8 s), end silence (1.2 s), barge-in and DTMF.
- **"Amazon Lex needs active session for Q In Connect"**: once you set your own Lex session attributes, Connect no longer injects the AI session. Pass `x-amz-lex:q-in-connect:session-arn` = `$.Wisdom.SessionArn` yourself (the template does).
- **Laptop speakers**: with barge-in on, the AI hears its own echo. Use a headset for demos.
- **Detail view `Sections does not match schema`**: label/value pairs belong in `AttributeBar`; `Sections` takes strings or `TemplateString`.
- **Tool names**: AI tool names allow letters, numbers and underscores only, so modules are exposed as `SendOtp` / `VerifyOtp`.
- **Module input** is read with `$.Modules.Input.<name>`; the caller number inside a module is `$.CustomerEndpoint.Address`.
- **Assistant quota**: 5 AI agent domains per account and Region.

## Security notes

- The OTP is never stored in contact attributes, summaries or the screen pop; the prompt forbids repeating it.
- Spoken codes can appear in Lex/AI transcripts. Turn on Contact Lens redaction, or ask callers to use the keypad.
- Codes are single use, expire, are bound to the contact ID and lock after 3 failed attempts (enforced by the OTP backend).

## Clean up

```bash
python3 cleanup.py --instance-id <INSTANCE_ID> --region us-west-2
```

Then delete the AI agent and the Conversational AI bot in the admin website.

## License

MIT
