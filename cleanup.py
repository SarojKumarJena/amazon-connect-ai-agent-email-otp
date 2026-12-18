#!/usr/bin/env python3
"""
Remove everything deploy.py created for a prefix (flows, modules, security profile,
queues, AI prompt). Console-created items (AI agent, Conversational AI bot) are listed
for you to delete by hand. Your OTP Lambdas / DynamoDB / SES are never touched.

    python3 cleanup.py --instance-id <id> [--prefix SecureLife-AiAgent-] [--region us-west-2] [--yes]
"""
import argparse, sys, time
import boto3


def pages(fn, key, **kw):
    tok = None
    while True:
        r = fn(**kw, **({"NextToken": tok} if tok else {}))
        yield from r.get(key, [])
        tok = r.get("NextToken")
        if not tok:
            break


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--instance-id", required=True)
    ap.add_argument("--region", default="us-west-2")
    ap.add_argument("--prefix", default="SecureLife-AiAgent-")
    ap.add_argument("--yes", action="store_true", help="do not ask for confirmation")
    a = ap.parse_args()
    if len(a.prefix) < 4:
        sys.exit("Refusing to run with a prefix shorter than 4 characters")
    c = boto3.client("connect", region_name=a.region)
    qc = boto3.client("qconnect", region_name=a.region)
    I, P = a.instance_id, a.prefix

    flows = [f for f in pages(c.list_contact_flows, "ContactFlowSummaryList", InstanceId=I,
                              ContactFlowTypes=["CONTACT_FLOW"]) if f["Name"].startswith(P)]
    mods = [m for m in pages(c.list_contact_flow_modules, "ContactFlowModulesSummaryList", InstanceId=I)
            if m["Name"].startswith(P)]
    sps = [s for s in pages(c.list_security_profiles, "SecurityProfileSummaryList", InstanceId=I)
           if s["Name"].startswith(P)]
    queues = [q for q in pages(c.list_queues, "QueueSummaryList", InstanceId=I, QueueTypes=["STANDARD"])
              if q["Name"].startswith(P)]
    prompts = [(asst["assistantId"], p) for asst in qc.list_assistants()["assistantSummaries"]
               for p in qc.list_ai_prompts(assistantId=asst["assistantId"])["aiPromptSummaries"]
               if p["name"].startswith(P)]

    print("Will delete:")
    for label, items in [("flows", [f["Name"] for f in flows]), ("modules", [m["Name"] for m in mods]),
                         ("security profiles", [s["Name"] for s in sps]), ("queues", [q["Name"] for q in queues]),
                         ("AI prompts", [p["name"] for _, p in prompts])]:
        print(f"  {label}: {', '.join(items) or '-'}")
    if not (flows or mods or sps or queues or prompts):
        print("Nothing to delete."); return
    if not a.yes and input("Type DELETE to continue: ") != "DELETE":
        sys.exit("Cancelled")

    for f in flows:
        c.delete_contact_flow(InstanceId=I, ContactFlowId=f["Id"]); print("  deleted flow", f["Name"])
    for m in mods:
        c.delete_contact_flow_module(InstanceId=I, ContactFlowModuleId=m["Id"]); print("  deleted module", m["Name"])
    for s in sps:
        c.delete_security_profile(InstanceId=I, SecurityProfileId=s["Id"]); print("  deleted security profile", s["Name"])
    for q in queues:
        rps = list(pages(c.list_routing_profiles, "RoutingProfileSummaryList", InstanceId=I))
        for rp in rps:
            refs = [x for x in pages(c.list_routing_profile_queues, "RoutingProfileQueueConfigSummaryList",
                                     InstanceId=I, RoutingProfileId=rp["Id"]) if x["QueueId"] == q["Id"]]
            if refs:
                c.disassociate_routing_profile_queues(InstanceId=I, RoutingProfileId=rp["Id"], QueueReferences=[
                    {"QueueId": x["QueueId"], "Channel": x["Channel"]} for x in refs])
        try:
            c.delete_queue(InstanceId=I, QueueId=q["Id"]); print("  deleted queue", q["Name"])
        except c.exceptions.ClientError as e:
            print("  could not delete queue", q["Name"], "-", e.response["Error"]["Message"])
    for aid, p in prompts:
        qc.delete_ai_prompt(assistantId=aid, aiPromptId=p["aiPromptId"]); print("  deleted AI prompt", p["name"])
    print("Delete these by hand if you created them: AI agent and Conversational AI bot named", P + "...")


if __name__ == "__main__":
    main()
