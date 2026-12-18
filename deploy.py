#!/usr/bin/env python3
"""
Deploy the Amazon Connect AI agent + email OTP self-service demo.

Idempotent: every resource is looked up by name first and reused if it exists.

Step 1 (before the console steps):
    python3 deploy.py base  --instance-id <id> --generate-otp <lambda-name> --verify-otp <lambda-name>
      -> queues, flow modules (as AI agent tools), security profile, AI prompt, routing-profile queues

Step 2 (after you create the AI agent + Conversational AI bot in the console, see README):
    python3 deploy.py flows --instance-id <id> [--phone-number +1xxxxxxxxxx]
      -> agent screen-pop flow, inbound flow, optional phone number association

Common options: --region (default us-west-2), --prefix (default SecureLife-AiAgent-)
Requires boto3 >= 1.40 (CloudShell has it).
"""
import argparse, json, os, sys, uuid
import boto3

HERE = os.path.dirname(os.path.abspath(__file__))
QUEUES = {
    "Renewals": "Policy renewal callers",
    "Claims": "Claims callers",
    "Payments": "Premium payment callers",
    "CustomerService": "Update details callers",
    "General": "General and unverified callers",
}
MENU = [("PolicyRenewal", "Renewals"), ("Claims", "Claims"), ("PremiumPayment", "Payments"),
        ("UpdateDetails", "CustomerService"), ("GeneralAgent", "General")]
MODEL_ID = "us.anthropic.claude-haiku-4-5-20251001-v1:0"


def pages(fn, key, **kw):
    tok = None
    while True:
        r = fn(**kw, **({"NextToken": tok} if tok else {}))
        yield from r.get(key, [])
        tok = r.get("NextToken")
        if not tok:
            break


class Ctx:
    def __init__(self, a):
        self.a = a
        self.P = a.prefix
        self.I = a.instance_id
        self.connect = boto3.client("connect", region_name=a.region)
        self.lam = boto3.client("lambda", region_name=a.region)
        self.qc = boto3.client("qconnect", region_name=a.region)
        self.lex = boto3.client("lexv2-models", region_name=a.region)
        self.region = a.region
        self.account = boto3.client("sts", region_name=a.region).get_caller_identity()["Account"]

    # ---- helpers ------------------------------------------------------------
    def queue_map(self):
        return {q["Name"]: q for q in pages(self.connect.list_queues, "QueueSummaryList",
                                            InstanceId=self.I, QueueTypes=["STANDARD"])}

    def hours_id(self):
        hs = list(pages(self.connect.list_hours_of_operations, "HoursOfOperationSummaryList", InstanceId=self.I))
        h = next((h for h in hs if h["Name"] == "Basic Hours"), hs[0] if hs else None)
        if not h:
            sys.exit("No hours of operation found in the instance")
        return h["Id"]

    def module_by_name(self, name):
        return next((m for m in pages(self.connect.list_contact_flow_modules, "ContactFlowModulesSummaryList",
                                      InstanceId=self.I) if m["Name"] == name), None)

    def flow_by_name(self, name):
        return next((f for f in pages(self.connect.list_contact_flows, "ContactFlowSummaryList",
                                      InstanceId=self.I, ContactFlowTypes=["CONTACT_FLOW"])
                     if f["Name"] == name), None)

    def assistant(self):
        al = self.qc.list_assistants()["assistantSummaries"]
        if not al:
            sys.exit("No AI agent domain found. Add one under the instance > AI agents in the AWS console.")
        want = self.a.assistant_name
        a = next((x for x in al if x["name"] == want), None) if want else None
        return a or al[0]

    def lambda_arn(self, name):
        arn = self.lam.get_function(FunctionName=name)["Configuration"]["FunctionArn"]
        assoc = list(pages(self.connect.list_lambda_functions, "LambdaFunctions", InstanceId=self.I))
        if arn not in assoc:
            self.connect.associate_lambda_function(InstanceId=self.I, FunctionArn=arn)
            print("  associated Lambda with instance:", name)
        return arn

    # ---- step 1 -------------------------------------------------------------
    def queues(self):
        qm, hid = self.queue_map(), None
        for k, desc in QUEUES.items():
            name = self.P + k
            if name in qm:
                print("  queue exists:", name)
                continue
            hid = hid or self.hours_id()
            self.connect.create_queue(InstanceId=self.I, Name=name, Description="SecureLife demo - " + desc,
                                      HoursOfOperationId=hid)
            print("  queue created:", name)

    def modules(self):
        gen = self.lambda_arn(self.a.generate_otp)
        ver = self.lambda_arn(self.a.verify_otp)
        specs = [
            ("SendOtp", gen, {"phone": "$.CustomerEndpoint.Address"},
             {"status": "$.External.status", "maskedEmail": "$.External.maskedEmail",
              "firstName": "$.External.firstName", "expiresInMinutes": "$.External.expiresInMinutes"},
             {"status": "ERROR"}, "module-sendotp.settings.json",
             "Sends a 6-digit one-time passcode (OTP) to the caller's registered email, found using the caller's "
             "phone number. Call this when the caller agrees to be verified, or asks for a new code. Takes no input. "
             "Returns status (SENT, NOT_FOUND, MULTIPLE_FOUND, NO_EMAIL, RATE_LIMITED, RESEND_LIMIT, ERROR), "
             "maskedEmail, firstName and expiresInMinutes."),
            ("VerifyOtp", ver, {"otp": "$.Modules.Input.otp"},
             {"status": "$.External.status", "attemptsLeft": "$.External.attemptsLeft"},
             {"status": "ERROR", "attemptsLeft": "0"}, "module-verifyotp.settings.json",
             "Checks the 6-digit one-time passcode (OTP) the caller gave, by voice or keypad. Call only after "
             "SendOtp returned SENT. Input otp must be exactly 6 digits, no spaces. Returns status (VALID, INVALID, "
             "EXPIRED, LOCKED, NOT_FOUND, BAD_REQUEST, ERROR) and attemptsLeft."),
        ]
        out = {}
        for short, arn, params, ok, err, settings_file, desc in specs:
            name = self.P + short
            ids = {k: str(uuid.uuid4()) for k in ["invoke", "ok", "err"]}
            content = {
                "Version": "2019-10-30", "StartAction": ids["invoke"],
                "Metadata": {"entryPointPosition": {"x": 40, "y": 40}, "ActionMetadata": {
                    ids["invoke"]: {"position": {"x": 215, "y": 90}},
                    ids["ok"]: {"position": {"x": 540, "y": 120}},
                    ids["err"]: {"position": {"x": 540, "y": 350}}}},
                "Actions": [
                    {"Identifier": ids["invoke"], "Type": "InvokeLambdaFunction",
                     "Parameters": {"LambdaFunctionARN": arn, "InvocationTimeLimitSeconds": "8",
                                    "InvocationType": "SYNCHRONOUS", "LambdaInvocationAttributes": params,
                                    "ResponseValidation": {"ResponseType": "STRING_MAP"}},
                     "Transitions": {"NextAction": ids["ok"],
                                     "Errors": [{"NextAction": ids["err"], "ErrorType": "NoMatchingError"}]}},
                    {"Identifier": ids["ok"], "Type": "EndFlowModuleExecution",
                     "Parameters": {"ResultData": ok}, "Transitions": {}},
                    {"Identifier": ids["err"], "Type": "EndFlowModuleExecution",
                     "Parameters": {"ResultData": err}, "Transitions": {}}],
                "Settings": {"InputParameters": [], "OutputParameters": [], "Transitions": [
                    {"DisplayName": "Success", "ReferenceName": "Success", "Description": ""},
                    {"DisplayName": "Error", "ReferenceName": "Error", "Description": ""}]}}
            settings = open(os.path.join(HERE, "modules", settings_file)).read()
            ex = self.module_by_name(name)
            if ex:
                self.connect.update_contact_flow_module_content(InstanceId=self.I, ContactFlowModuleId=ex["Id"],
                                                                Content=json.dumps(content), Settings=settings)
                mid, marn = ex["Id"], ex["Arn"]
                print("  module updated:", name)
            else:
                r = self.connect.create_contact_flow_module(
                    InstanceId=self.I, Name=name, Description=desc, Content=json.dumps(content),
                    Settings=settings, ExternalInvocationConfiguration={"Enabled": True})
                mid, marn = r["Id"], r["Arn"]
                print("  module created:", name)
            try:
                v = self.connect.create_contact_flow_module_version(InstanceId=self.I, ContactFlowModuleId=mid,
                                                                    Description="deploy.py")
                print("    published version", v.get("Version", ""))
            except self.connect.exceptions.ClientError as e:
                print("    version not created:", e.response["Error"]["Code"])
            out[short] = (mid, marn)
        return out

    def security_profile(self, mods):
        name = self.P + "ToolAccess"
        sps = list(pages(self.connect.list_security_profiles, "SecurityProfileSummaryList", InstanceId=self.I))
        allowed = [{"FlowModuleId": mid, "Type": "MCP"} for mid, _ in mods.values()]
        ex = next((s for s in sps if s["Name"] == name), None)
        if ex:
            self.connect.update_security_profile(InstanceId=self.I, SecurityProfileId=ex["Id"],
                                                 AllowedFlowModules=allowed)
            print("  security profile updated:", name)
        else:
            self.connect.create_security_profile(InstanceId=self.I, SecurityProfileName=name,
                                                 Description="Tool access for the AI agent (OTP modules)",
                                                 AllowedFlowModules=allowed)
            print("  security profile created:", name)

    def prompt(self):
        asst = self.assistant()
        aid = asst["assistantId"]
        name = self.P + "Prompt"
        text = open(os.path.join(HERE, "ai-agent", "orchestration-prompt.yaml")).read()
        existing = [p for p in self.qc.list_ai_prompts(assistantId=aid)["aiPromptSummaries"] if p["name"] == name]
        cfg = {"textFullAIPromptEditTemplateConfiguration": {"text": text}}
        if existing:
            pid = existing[0]["aiPromptId"]
            self.qc.update_ai_prompt(assistantId=aid, aiPromptId=pid, templateConfiguration=cfg,
                                     visibilityStatus="PUBLISHED")
            print("  AI prompt updated:", name)
        else:
            pid = self.qc.create_ai_prompt(assistantId=aid, name=name, type="ORCHESTRATION", templateType="TEXT",
                                           modelId=MODEL_ID, apiFormat="MESSAGES", templateConfiguration=cfg,
                                           visibilityStatus="PUBLISHED",
                                           description="Voice self-service: email OTP, service menu, transfer"
                                           )["aiPrompt"]["aiPromptId"]
            print("  AI prompt created:", name)
        v = self.qc.create_ai_prompt_version(assistantId=aid, aiPromptId=pid)["aiPrompt"]
        print("    prompt version:", v.get("versionNumber", "?"), "in domain", asst["name"])

    def routing_profile_queues(self):
        if not self.a.routing_profile:
            return
        rps = list(pages(self.connect.list_routing_profiles, "RoutingProfileSummaryList", InstanceId=self.I))
        rp = next((r for r in rps if r["Name"] == self.a.routing_profile), None)
        if not rp:
            print("  routing profile not found:", self.a.routing_profile); return
        have = {q["QueueId"] for q in pages(self.connect.list_routing_profile_queues,
                                            "RoutingProfileQueueConfigSummaryList", InstanceId=self.I,
                                            RoutingProfileId=rp["Id"]) if q["Channel"] == "VOICE"}
        qm = self.queue_map()
        cfg = [{"QueueReference": {"QueueId": qm[self.P + k]["Id"], "Channel": "VOICE"}, "Priority": 1, "Delay": 0}
               for k in QUEUES if qm[self.P + k]["Id"] not in have]
        if cfg:
            self.connect.associate_routing_profile_queues(InstanceId=self.I, RoutingProfileId=rp["Id"],
                                                          QueueConfigs=cfg)
        print(f"  routing profile '{rp['Name']}': {len(cfg)} queue(s) added")

    # ---- step 2 -------------------------------------------------------------
    def upsert_flow(self, name, content, desc):
        ex = self.flow_by_name(name)
        try:
            if ex:
                self.connect.update_contact_flow_content(InstanceId=self.I, ContactFlowId=ex["Id"],
                                                         Content=json.dumps(content))
                print("  flow updated:", name); return ex
            r = self.connect.create_contact_flow(InstanceId=self.I, Name=name, Type="CONTACT_FLOW",
                                                 Description=desc, Content=json.dumps(content))
            print("  flow created:", name)
            return {"Id": r["ContactFlowId"], "Arn": r["ContactFlowArn"]}
        except self.connect.exceptions.InvalidContactFlowException as e:
            sys.exit(f"{name} rejected: {json.dumps(e.response.get('problems', e.response), default=str)}")

    def bot_alias_arn(self):
        name = self.a.bot_name or (self.P + "Bot")
        bot = next((b for b in self.lex.list_bots(maxResults=100)["botSummaries"] if b["botName"] == name), None)
        if not bot:
            sys.exit(f"Conversational AI bot '{name}' not found. Create it first (README step 4).")
        al = [a for a in self.lex.list_bot_aliases(botId=bot["botId"])["botAliasSummaries"]
              if a["botAliasName"] != "TestBotAlias"]
        if not al:
            sys.exit("Bot has no alias other than TestBotAlias. Create a version and an alias (README step 4).")
        alias = sorted(al, key=lambda a: a["lastUpdatedDateTime"])[-1]
        return f"arn:aws:lex:{self.region}:{self.account}:bot-alias/{bot['botId']}/{alias['botAliasId']}"

    def flows(self):
        qm = self.queue_map()
        Q = {k: qm[self.P + k]["Arn"] for k in QUEUES}
        bot_alias = self.bot_alias_arn()
        asst_arn = self.assistant()["assistantArn"]

        view = json.load(open(os.path.join(HERE, "flows", "agent-view.template.json")))
        view_text = json.dumps(view).replace("{{REGION}}", self.region)
        view_flow = self.upsert_flow(self.P + "AgentView", json.loads(view_text),
                                     "Agent screen pop: verification + customer profile + AI summary")

        inbound = open(os.path.join(HERE, "flows", "inbound-flow.template.json")).read()
        for k, v in {"{{ASSISTANT_ARN}}": asst_arn, "{{BOT_ALIAS_ARN}}": bot_alias,
                     "{{AGENT_VIEW_FLOW_ARN}}": view_flow["Arn"],
                     **{"{{QUEUE_%s}}" % k.upper(): v for k, v in Q.items()}}.items():
            inbound = inbound.replace(k, v)
        flow = self.upsert_flow(self.P + "InboundFlow", json.loads(inbound),
                                "AI agent self-service: email OTP + menu + queue")

        if self.a.phone_number:
            nums = list(pages(self.connect.list_phone_numbers_v2, "ListPhoneNumbersSummaryList",
                              TargetArn=f"arn:aws:connect:{self.region}:{self.account}:instance/{self.I}"))
            n = next((x for x in nums if x["PhoneNumber"] == self.a.phone_number), None)
            if not n:
                print("  phone number not found in instance:", self.a.phone_number)
            else:
                self.connect.associate_phone_number_contact_flow(PhoneNumberId=n["PhoneNumberId"],
                                                                 InstanceId=self.I, ContactFlowId=flow["Id"])
                print("  phone number now uses the inbound flow:", self.a.phone_number)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=["base", "flows"])
    ap.add_argument("--instance-id", required=True)
    ap.add_argument("--region", default="us-west-2")
    ap.add_argument("--prefix", default="SecureLife-AiAgent-")
    ap.add_argument("--generate-otp", help="GenerateOtp Lambda name or ARN (step base)")
    ap.add_argument("--verify-otp", help="VerifyOtp Lambda name or ARN (step base)")
    ap.add_argument("--assistant-name", help="AI agent domain name (default: first domain)")
    ap.add_argument("--routing-profile", default="Basic Routing Profile",
                    help="Add the new queues to this routing profile ('' to skip)")
    ap.add_argument("--bot-name", help="Conversational AI bot name (default <prefix>Bot)")
    ap.add_argument("--phone-number", help="E.164 number to point at the inbound flow (step flows)")
    a = ap.parse_args()
    c = Ctx(a)
    if a.step == "base":
        if not (a.generate_otp and a.verify_otp):
            sys.exit("--generate-otp and --verify-otp are required for step base")
        print("Queues");               c.queues()
        print("Flow modules (tools)"); mods = c.modules()
        print("Security profile");     c.security_profile(mods)
        print("AI prompt");            c.prompt()
        print("Routing profile");      c.routing_profile_queues()
    else:
        print("Flows");                c.flows()
    print("DONE")


if __name__ == "__main__":
    main()
