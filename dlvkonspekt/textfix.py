"""Правка типичных ошибок распознавания и работа с числами."""
import re

LAT2CYR = dict(zip("ABCEHIKMOPTXaceiopxy", "АВСЕНІКМОРТХасеіорху"))
CYR2LAT = {v: k for k, v in LAT2CYR.items()}
ACR = """IP TCP UDP MAC LAN WAN VLAN DNS DHCP NAT ACL OSPF RIP BGP EIGRP STP VPN VTP PC PPP PPPOE HTTP HTTPS
FTP SSH TFTP SNMP ICMP ARP MTU TTL ID CPE POE COM AUX ACK SYN SIP TOP PAT ISP TCP/IP""".split()
_ACR = {"".join(LAT2CYR.get(c, c) for c in a): a for a in ACR}
_CYR = re.compile(r"[А-Яа-яІіЇїЄєҐґЁё]")
_LAT = re.compile(r"[A-Za-z]")
IPLIKE = re.compile(r"(?<![\w.])(?:[\dOОоoIlІі|]{1,3}[.,]){3}[\dOОоoIlІі|]{1,3}(?:/\d{1,2})?(?![\w])")
IP = re.compile(r"(?<![\d.])(\d{1,3}(?:\.\d{1,3}){3})(/\d{1,2})?(?![\d])")
_D = str.maketrans("OОоoIlІі|,", "000011111.")


WORDS = {"ріпд": "ping", "ріпg": "ping", "рiпд": "ping", "VolP": "VoIP", "VоІР": "VoIP", "--": "—", "УГАМ": "VLAN",
         "МОІР": "VoIP", "УоІР": "VoIP", "УОІР": "VoIP", "МоІР": "VoIP", "УоТР": "VoIP"}
PORT = re.compile(r"(?<![^\W\d_])([GСC6]|[FЕE]|[SЅ])([iіІ1l]|[aа]|[eе])([0-9]?)[oоOО0]/([0-9oOоО])(?![^\W\d_])")


def fix_port(w):
    """Gi0/1, Fa0/1, Se0/0/0 часто читаются с буквой o вместо нуля или кириллицей."""
    def f(m):
        a = {"С": "G", "C": "G", "6": "G", "Е": "F", "E": "F", "Ѕ": "S"}.get(m[1], m[1])
        b = {"G": "i", "F": "a", "S": "e"}[a]
        return a + b + m[3] + "0/" + ("0" if m[4] in "oOоО" else m[4])
    return PORT.sub(f, w)


def fix_word(w):
    for a, b in WORDS.items():
        if w == a or w.startswith(a + "-"):
            w = b + w[len(a):]
    w = fix_port(w)
    if PORT.search(w):
        return w
    if _CYR.search(w):
        core = w.strip(".,;:()«»\"'—-")
        if core in _ACR and core.isupper():
            return w.replace(core, _ACR[core])
    parts = re.split(r"([-/.,:;()])", w)
    return "".join(_fix_part(p) for p in parts)


def unify(texts):
    """«НК-1» то кириллицей, то латиницей: по всему документу берётся один, самый частый вариант."""
    from collections import Counter, defaultdict
    key = lambda t: "".join(LAT2CYR.get(c, c) for c in t)
    var = defaultdict(Counter)
    rx = re.compile(r"[^\W_]+(?:-[^\W_]+)*")
    for t in texts:
        for w in rx.findall(t):
            if _CYR.search(key(w)) and all(c in LAT2CYR or c in CYR2LAT or not c.isalpha() for c in w):
                var[key(w)][w] += 1
    best = {}
    for k, v in var.items():
        if len(v) > 1:
            top = max(v, key=lambda w: (v[w], bool(_CYR.search(w))))
            best.update({w: top for w in v if w != top})
    return (lambda t: rx.sub(lambda m: best.get(m[0], m[0]), t)) if best else (lambda t: t)


def _fix_part(p):
    if p in _ACR and p.isupper():
        return _ACR[p]
    c, l = _CYR.findall(p), _LAT.findall(p)
    if not c or not l:
        return p
    if all(ch in LAT2CYR for ch in l) and not all(ch in CYR2LAT for ch in c):
        return "".join(LAT2CYR.get(ch, ch) for ch in p)
    if all(ch in CYR2LAT for ch in c):
        return "".join(CYR2LAT.get(ch, ch) for ch in p)
    return p


def fix_ip(w):
    m = IPLIKE.search(w)
    if m and sum(ch.isdigit() for ch in m.group()) >= 4:
        a, _, mask = m.group().partition("/")
        return w[:m.start()] + a.translate(_D) + ("/" + mask if mask else "") + w[m.end():]
    return w


def ip_ok(ip, mask=""):
    return all(int(o) < 256 and (o == "0" or o[0] != "0") for o in ip.split(".")) and \
        (not mask or int(mask[1:]) <= 32)


def digit_tokens(s):
    """Все слова с цифрами: модели запрещено их менять или придумывать."""
    return [t for t in (x.strip(".,;:()[]«»\"'!?—–-") for x in re.split(r"[\s;]+", s)) if re.search(r"\d", t)]


def norm(s):
    return re.sub(r"[^\w./:]+", " ", s.lower()).strip()


CMD = re.compile(
    r"^(?:[\w.-]{1,30}(?:\([\w-]+\))?[#>]\s*\S|\[\w+@[^\]]+\]\s*[>/]|"
    r"/(?:ip|interface|system|routing|user|tool|queue|ppp|port|certificate|export|import)\b|"
    r"(?:enable|disable|conf(?:igure)? t(?:erminal)?|interface (?:range |vlan|g|f|e|lo|s)|ip (?:address|route|dhcp|nat|"
    r"default-gateway|domain|access|helper|name-server|routing|ssh)|no (?:shut|ip|switchport|cdp)|switchport |vlan \d|name [A-Z]|"
    r"show |ping \d|tracer(?:t|oute) |copy run|write mem|hostname |line (?:vty|con)|router (?:ospf|rip|eigrp|bgp)|"
    r"network \d|default-router |dns-server |spanning-tree |encapsulation |channel-group |exit$|end$|login$|"
    r"username |crypto key |transport input|access-list |ipconfig|netsh |sudo |apt ))", re.I)


def is_cmd(line):
    return bool(CMD.match(line)) and not _CYR.search(line)
