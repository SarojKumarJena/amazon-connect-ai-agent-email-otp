"""Architecture + call-sequence diagrams for the Amazon Connect AI agent OTP solution."""
import cairocffi as cairo

FONT = "DejaVu Sans"
INK = (0.13, 0.15, 0.20)
MUTED = (0.38, 0.42, 0.50)
COL = {  # fill, stroke
    "connect": ((0.90, 0.95, 1.00), (0.18, 0.42, 0.80)),
    "ai":      ((0.95, 0.92, 1.00), (0.48, 0.30, 0.78)),
    "module":  ((0.92, 0.98, 0.94), (0.20, 0.58, 0.36)),
    "lambda":  ((1.00, 0.95, 0.88), (0.88, 0.52, 0.12)),
    "data":    ((0.99, 0.93, 0.93), (0.78, 0.28, 0.28)),
    "people":  ((0.95, 0.95, 0.96), (0.40, 0.42, 0.48)),
}


def rrect(c, x, y, w, h, r=12):
    c.new_path()
    c.arc(x + w - r, y + r, r, -1.5708, 0)
    c.arc(x + w - r, y + h - r, r, 0, 1.5708)
    c.arc(x + r, y + h - r, r, 1.5708, 3.1416)
    c.arc(x + r, y + r, r, 3.1416, 4.7124)
    c.close_path()


def text(c, s, x, y, size=13, bold=False, color=INK, center=True):
    c.select_font_face(FONT, cairo.FONT_SLANT_NORMAL,
                       cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL)
    c.set_font_size(size)
    c.set_source_rgb(*color)
    for i, line in enumerate(s.split("\n")):
        ext = c.text_extents(line)
        tx = x - ext[2] / 2 - ext[0] if center else x
        c.move_to(tx, y + i * (size + 4))
        c.show_text(line)


def box(c, x, y, w, h, title, sub="", kind="connect"):
    fill, stroke = COL[kind]
    rrect(c, x, y, w, h)
    c.set_source_rgb(*fill); c.fill_preserve()
    c.set_source_rgb(*stroke); c.set_line_width(2); c.stroke()
    n_sub = sub.count("\n") + 1 if sub else 0
    top = y + h / 2 - (n_sub * 15) / 2 + (0 if sub else 5)
    text(c, title, x + w / 2, top, 14, True)
    if sub:
        text(c, sub, x + w / 2, top + 19, 11.5, False, MUTED)


def group(c, x, y, w, h, label):
    rrect(c, x, y, w, h, 16)
    c.set_source_rgb(0.985, 0.985, 0.99); c.fill_preserve()
    c.set_source_rgb(0.75, 0.77, 0.82); c.set_line_width(1.4)
    c.set_dash([6, 5]); c.stroke(); c.set_dash([])
    text(c, label, x + 16, y + 24, 13, True, MUTED, center=False)


def arrow(c, pts, label="", color=INK, lpos=None, dashed=False):
    c.set_source_rgb(*color); c.set_line_width(1.8)
    if dashed:
        c.set_dash([5, 4])
    c.move_to(*pts[0])
    for p in pts[1:]:
        c.line_to(*p)
    c.stroke(); c.set_dash([])
    (x1, y1), (x2, y2) = pts[-2], pts[-1]
    import math
    a = math.atan2(y2 - y1, x2 - x1)
    c.move_to(x2, y2)
    c.line_to(x2 - 11 * math.cos(a - 0.4), y2 - 11 * math.sin(a - 0.4))
    c.line_to(x2 - 11 * math.cos(a + 0.4), y2 - 11 * math.sin(a + 0.4))
    c.close_path(); c.fill()
    if label:
        lx, ly = lpos if lpos else ((pts[0][0] + pts[-1][0]) / 2, (pts[0][1] + pts[-1][1]) / 2 - 8)
        c.select_font_face(FONT, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
        c.set_font_size(11)
        ext = c.text_extents(label)
        c.set_source_rgb(1, 1, 1)
        c.rectangle(lx - ext[2] / 2 - 4, ly - 12, ext[2] + 8, 16); c.fill()
        text(c, label, lx, ly, 11, False, MUTED)


def architecture(path):
    W, H = 1600, 890
    s = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
    c = cairo.Context(s)
    c.set_source_rgb(1, 1, 1); c.paint()
    text(c, "Amazon Connect AI agent – conversational IVR with email OTP caller authentication",
         W / 2, 44, 22, True)
    text(c, "Native Connect AI agent (Amazon Q in Connect) • flow modules as MCP tools • existing OTP Lambdas unchanged",
         W / 2, 72, 13.5, False, MUTED)

    # caller
    box(c, 40, 330, 170, 90, "Caller", "voice call\nsays or types code", "people")
    box(c, 40, 560, 170, 80, "Caller inbox", "6-digit OTP email", "people")

    group(c, 250, 110, 820, 640, "Amazon Connect instance")
    box(c, 280, 330, 200, 90, "Inbound flow", "welcome • session\nlistening settings", "connect")
    box(c, 530, 330, 200, 90, "Conversational AI bot", "Amazon Lex\nAI agent intent", "connect")
    box(c, 790, 150, 250, 110, "Connect AI agent", "Orchestrator + prompt\nLLM on Amazon Bedrock\nSelf Service default", "ai")
    box(c, 790, 295, 250, 55, "SendOtp", "flow module as MCP tool", "module")
    box(c, 790, 365, 250, 55, "VerifyOtp", "flow module as MCP tool", "module")
    box(c, 790, 455, 250, 65, "Escalate / Complete", "return-to-control tools", "ai")
    box(c, 280, 560, 200, 90, "Customer Profiles", "name • email • phone\naccount number", "data")
    box(c, 530, 560, 200, 90, "Queues", "Renewals • Claims\nPayments • CS • General", "connect")
    box(c, 790, 560, 250, 90, "Agent Workspace", "DefaultAgentUI event flow\nDetail view screen pop", "connect")
    box(c, 530, 160, 200, 80, "Security profile", "tool access to modules", "connect")

    group(c, 1110, 110, 460, 640, "OTP backend (existing stack, unchanged)")
    box(c, 1140, 290, 190, 70, "GenerateOtp", "AWS Lambda", "lambda")
    box(c, 1140, 400, 190, 70, "VerifyOtp", "AWS Lambda", "lambda")
    box(c, 1360, 170, 190, 70, "Customer Profiles", "lookup by phone", "data")
    box(c, 1360, 290, 190, 70, "Amazon DynamoDB", "OTP hash • attempts", "data")
    box(c, 1360, 400, 190, 70, "Secrets Manager", "HMAC signing key", "data")
    box(c, 1140, 560, 190, 70, "Amazon SES", "sends OTP email", "data")

    arrow(c, [(210, 375), (280, 375)], "1 call")
    arrow(c, [(480, 375), (530, 375)], "2")
    arrow(c, [(730, 375), (760, 375), (760, 235), (790, 235)], "3 converse", lpos=(762, 300))
    arrow(c, [(730, 200), (790, 200)], "", COL["ai"][1], dashed=True)
    text(c, "grants", 760, 192, 10.5, False, MUTED)
    arrow(c, [(915, 260), (915, 295)], "4 / 6 tool calls", lpos=(975, 282))
    arrow(c, [(1040, 322), (1140, 322)], "4 invoke", COL["lambda"][1], lpos=(1105, 314))
    arrow(c, [(1040, 392), (1090, 392), (1090, 435), (1140, 435)], "6 invoke", COL["lambda"][1], lpos=(1112, 427))
    arrow(c, [(1330, 315), (1360, 315)], "", COL["data"][1])
    arrow(c, [(1235, 290), (1235, 205), (1360, 205)], "", COL["data"][1], dashed=True)
    arrow(c, [(1330, 425), (1345, 425), (1345, 340), (1360, 340)], "", COL["data"][1])
    arrow(c, [(1330, 445), (1360, 445)], "", COL["data"][1])
    arrow(c, [(1160, 360), (1160, 380), (1125, 380), (1125, 595), (1140, 595)], "", COL["data"][1])
    arrow(c, [(1140, 615), (1100, 615), (1100, 770), (125, 770), (125, 640)], "5 email OTP", COL["lambda"][1], lpos=(620, 765))
    arrow(c, [(1040, 210), (1058, 210), (1058, 487), (1040, 487)], "7", COL["ai"][1], lpos=(1058, 450))
    arrow(c, [(790, 487), (380, 487), (380, 420)], "8 Tool = Escalate", lpos=(580, 480))
    arrow(c, [(380, 420), (380, 560)], "9 profile", lpos=(420, 530))
    arrow(c, [(480, 605), (530, 605)], "10")
    arrow(c, [(730, 605), (790, 605)], "11 screen pop", lpos=(760, 590))

    # legend
    lx, ly = 250, 820
    text(c, "Flow:", lx, ly, 13, True, INK, center=False)
    steps = ["1 Caller dials in   2 Flow starts AI session, hands to bot   3 AI agent converses   4 SendOtp → GenerateOtp",
             "5 Code emailed   6 VerifyOtp → VerifyOtp Lambda   7 AI hands back   8 Escalate returns menu choice + verification",
             "9 Flow loads customer profile   10 Routed to queue by menu choice   11 Agent sees verified details + AI summary"]
    for i, st in enumerate(steps):
        text(c, st, lx + 50, ly + i * 22, 12.5, False, MUTED, center=False)
    s.write_to_png(path)


def sequence(path):
    W, H = 1600, 1000
    s = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
    c = cairo.Context(s)
    c.set_source_rgb(1, 1, 1); c.paint()
    text(c, "Call sequence – AI agent verifies the caller with an email OTP", W / 2, 44, 22, True)
    lanes = [("Caller", "people"), ("Connect flow", "connect"), ("Lex bot", "connect"),
             ("AI agent", "ai"), ("OTP modules", "module"), ("OTP Lambdas", "lambda"), ("Agent", "people")]
    xs = [110 + i * 230 for i in range(len(lanes))]
    for (name, kind), x in zip(lanes, xs):
        box(c, x - 90, 70, 180, 50, name, "", kind)
        c.set_source_rgb(0.80, 0.82, 0.86); c.set_line_width(1.2); c.set_dash([4, 4])
        c.move_to(x, 120); c.line_to(x, H - 40); c.stroke(); c.set_dash([])
    msgs = [
        (0, 1, "Dials SecureLife"), (1, 2, "Starts bot with AI session + listening settings"),
        (2, 3, "\"I want to renew my policy\""), (3, 0, "Asks consent to send a code"),
        (3, 4, "SendOtp"), (4, 5, "GenerateOtp(phone)"), (5, 0, "Email: 6-digit code"),
        (5, 3, "SENT • masked email • first name"), (0, 3, "Says or types the code"),
        (3, 4, "VerifyOtp(otp)"), (4, 5, "VerifyOtp(otp)"), (5, 3, "VALID"),
        (3, 0, "Verified – offers menu / confirms renewal"), (3, 1, "Escalate: VERIFIED, PolicyRenewal, summary"),
        (1, 1, "Customer Profiles lookup → contact attributes"), (1, 6, "Queue: Renewals • event hook"),
        (6, 6, "Detail view: verified, name, email, account, summary")]
    y = 160
    for a, b, label in msgs:
        color = COL["lambda"][1] if 5 in (a, b) else INK
        if a == b:
            x = xs[a]
            arrow(c, [(x, y), (x + 50, y), (x + 50, y + 22), (x + 8, y + 22)], "", color)
            text(c, label, x + 60 if x < 1300 else x - 380, y + 16, 12, False, MUTED, center=False)
            y += 50
            continue
        arrow(c, [(xs[a], y), (xs[b], y)], "", color)
        text(c, label, (xs[a] + xs[b]) / 2, y - 8, 12, False, MUTED)
        y += 46
    s.write_to_png(path)


if __name__ == "__main__":
    import sys
    out = sys.argv[1] if len(sys.argv) > 1 else "."
    architecture(f"{out}/architecture.png")
    sequence(f"{out}/call-sequence.png")
    print("ok")
