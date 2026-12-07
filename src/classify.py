"""Rule-based, multilingual (en / zh / nl, plus a few ja) headline classifier and a tiny lexicon
sentiment. Multi-label: a headline can carry several categories. Deterministic, no LLM.

Categories (generic + target-specific):
  earnings_guidance, analyst_rating, product_launch (games / devices / tools), clinical_trial,
  regulatory_approval (FDA/EMA etc.), drug_pricing_policy, export_controls_china, china_related,
  legal, m_and_a, management, capital_return_financing, sec_filing, macro_sector, market_move
  (headline only reports the stock moving), other.
"""
import re

def _rx(*pats):
    return re.compile("|".join(pats), re.I)

RULES = [
    ("earnings_guidance", _rx(r"\bearnings\b", r"\bresults\b(?!.*\btrial)", r"\bquarter(ly)?\b", r"\bQ[1-4]\b", r"\bFY ?\d{2}",
                               r"\bEPS\b", r"\brevenue", r"\bguidance\b", r"\boutlook\b", r"\bforecast", r"\bbookings\b",
                               r"\bprofit", r"\bsales (rose|fell|grew|jump|beat|miss)", r"\bbeats?\b.*\bestimates",
                               r"\bmiss(es)? (estimates|expectations)", r"财报", r"业绩", r"营收", r"净利", r"季度", r"指引",
                               r"kwartaal", r"jaarcijfers", r"\bomzet\b", r"\bwinst\b", r"決算", r"\borders?\b.*\b(bill|beat|miss|q[1-4])",
                               r"\bnet bookings\b", r"\b(order intake|bookings) ")),
    ("analyst_rating", _rx(r"\bupgrade", r"\bdowngrade", r"price target", r"\bPT\b", r"\brating\b", r"\boverweight\b",
                            r"\bunderweight\b", r"\boutperform\b", r"\bunderperform\b", r"\bbuy rating", r"\bsell rating",
                            r"initiat\w* (coverage|at)", r"\banalyst", r"\breiterat", r"\bneutral\b", r"\bequal[- ]weight",
                            r"评级", r"目标价", r"上调", r"下调", r"koersdoel", r"kooptip", r"\badvies\b", r"目標株価", r"格上げ", r"格下げ")),
    ("product_launch", _rx(r"\blaunch", r"\brelease", r"\btrailer\b", r"\bgameplay\b", r"\bunveil", r"\bpre-?order",
                            r"\breveal", r"\bdelay", r"\bpostpone", r"\bpushed back\b", r"\brelease date\b", r"\bday one\b", r"\bpatch\b",
                            r"\bDLC\b", r"\bGTA Online\b", r"\bHigh[- ]NA\b",
                            r"\bEUV\b", r"\bmachine(s)?\b.*\b(ship|deliver)", r"发布", r"上市", r"推出", r"预告", r"跳票", r"延期",
                            r"lancering", r"発売")),
    ("sales_reception", _rx(r"\bcopies\b", r"\bunits? sold\b", r"\bsold\b", r"\bsales\b", r"\brecord[- ]breaking\b",
                             r"\b(billion|million|bn)\b.*\b(sales|revenue|day one|first day|launch)", r"\bMetacritic\b",
                             r"\breview(s|ed)?\b", r"\bscore\b", r"\bbest[- ]selling\b", r"\bplayers\b", r"\bdownloads?\b",
                             r"销量", r"销售额", r"评分", r"\bverkocht")),
    ("clinical_trial", _rx(r"\btrial", r"\bphase ?(1|2|3|i{1,3})\b", r"\btopline\b", r"\bdata (show|from|at)\b", r"\bclinical data\b", r"\bclinical\b", r"\bstudy\b",
                            r"\bretatrutide\b", r"\borforglipron\b", r"\bdonanemab\b", r"\befficacy\b", r"\bweight loss\b",
                            r"临床", r"试验", r"\bstudie\b", r"臨床", r"治験")),
    ("regulatory_approval", _rx(r"\bFDA\b", r"\bapprov", r"\bEMA\b", r"\bCHMP\b", r"\blabel\b", r"\bclearance\b",
                                 r"\bauthori[sz]", r"\bNICE\b", r"获批", r"批准", r"药监", r"承認", r"goedkeuring")),
    ("drug_pricing_policy", _rx(r"\bdrug pric", r"\bpricing\b", r"\bMedicare\b", r"\bMedicaid\b", r"\bTrumpRx\b",
                                 r"\bmost[- ]favou?red[- ]nation\b", r"\bMFN\b", r"\bIRA\b", r"\bprice (cut|reduction)s?\b",
                                 r"\bcheaper\b", r"\bcompounded\b", r"\bcompounding\b", r"\breimburse", r"药价", r"医保")),
    ("export_controls_china", _rx(r"\bexport (control|curb|restriction|licen|ban)", r"\bchip (controls|curbs|restrictions|ban)",
                                   r"\bMATCH (Act|bill)\b", r"\bservicing\b.*\bChina", r"\bDUV\b", r"\bBIS\b", r"\bentity list\b", r"\bsanction",
                                   r"出口管制", r"禁令", r"\bexportbeperking", r"\bexportvergunning", r"実体リスト", r"輸出規制")),
    ("china_related", _rx(r"\bChina\b", r"\bChinese\b", r"\bBeijing\b", r"\bShanghai\b", r"\bHuawei\b", r"\bSMIC\b",
                           r"\bTencent\b", r"中国", r"国产", r"华为", r"腾讯", r"\bChina'?s\b", r"中国市場")),
    ("patent_ip", _rx(r"\bpatent", r"\btrademark", r"\bintellectual property", r"专利")),
    ("legal", _rx(r"\blawsuit", r"\bsues?\b", r"\bsued\b", r"\bcourt\b", r"\bsettle", r"\blitigation", r"\bclass action",
                  r"\binfring", r"\bantitrust\b", r"\binvestigation\b", r"\bprobe\b", r"\bjury\b", r"\bfine[ds]?\b", r"诉讼",
                  r"起诉", r"法院", r"\brechtszaak", r"訴訟")),
    ("m_and_a", _rx(r"\bacqui(re|sition|red|res)", r"\bmerger\b", r"\btakeover\b", r"\bbuyout\b", r"\bto buy\b", r"\bdeal to\b",
                    r"\bagreement to be acquired\b", r"\bstake\b", r"\bdivest", r"收购", r"并购", r"\boverna(me|men)\b", r"買収")),
    ("management", _rx(r"\bCEO\b", r"\bCFO\b", r"\bchief executive\b", r"\bexecutive\b", r"\bappoint", r"\bresign",
                       r"\bsteps? down\b", r"\bretire", r"\bboard of directors\b", r"\bnamed (president|chair)", r"\bZelnick\b",
                       r"\bRicks\b", r"\bFouquet\b", r"首席执行官", r"\bCEO\b", r"\btopman\b", r"\bbestuur")),
    ("capital_return_financing", _rx(r"\bbuyback", r"\brepurchase", r"\bdividend", r"\bnotes offering\b", r"\bsenior notes\b",
                                      r"\bbond (sale|offering)\b", r"\bshare offering\b", r"\bpublic offering\b", r"回购", r"分红",
                                      r"\binkoop", r"\bdividend")),
    ("sec_filing", _rx(r"^(8-K|10-Q|10-K|4|3|SC 13[DG](/A)?|144|S-8|DEF 14A|6-K|20-F|424B\d|FWP|11-K|SD)\s+-\s")),
    ("macro_sector", _rx(r"\btariff", r"\bFed\b", r"\binterest rate", r"\binflation\b", r"\bjobs report\b", r"\bCPI\b",
                         r"\bsemiconductor(s)? (stocks|sector|shares)", r"\bchip stocks\b", r"\bchipmakers?\b", r"\bsector\b",
                         r"\bWall Street\b", r"\bstocks? (rally|fall|slide|rise|close|open)", r"\bS&P 500\b", r"\bNasdaq\b",
                         r"\bDow\b", r"\bmarket(s)? (wrap|close|open)", r"\bpharma stocks\b", r"\bvideo game stocks\b",
                         r"\bAI (trade|stocks|bubble|spending|capex)", r"美股", r"半导体", r"芯片股", r"\bbeurs\b", r"\bAEX\b")),
    ("fund_holdings", _rx(r"\b(stock |share )?holdings (lifted|raised|increased|cut|trimmed|lowered|boosted|decreased)",
                           r"\b(acquires|sells|buys|purchases) [\d,]+ shares", r"\bposition in\b", r"\bstake (lifted|raised|cut|trimmed|boosted)")),
    ("market_move", _rx(r"\btrades -?[\d.]+ percent", r"\bshares? (rise|rises|rose|fall|falls|fell|jump|jumps|jumped|surge|surges|surged|slide|slides|slid|drop|drops|dropped|climb|climbs|sink|sinks|plunge|plunges|soar|soars|gain|gains|tumble|tumbles)",
                        r"\bstock (rises|rose|falls|fell|jumps|jumped|surges|surged|slides|slid|drops|dropped|climbs|sinks|plunges|soars|gains|tumbles)",
                        r"\b(is|are) (up|down|higher|lower)\b", r"\bpremarket\b", r"\bpre-market\b", r"\bafter-hours\b",
                        r"\bmovers\b", r"\btrading (higher|lower|up|down)\b", r"股价", r"大涨", r"大跌", r"涨", r"跌", r"\baandeel\b.*\b(stijgt|daalt)")),
]

POS = _rx(r"\bbeats?\b", r"\btops\b", r"\braises?\b", r"\braised\b", r"\bupgrade", r"\boutperform\b", r"\boverweight\b",
          r"\bapprov", r"\bsurge", r"\bsoar", r"\bjump", r"\brall(y|ies)\b", r"\brecord\b", r"\bstrong\b", r"\bboost",
          r"\bgains?\b", r"\brises?\b", r"\brose\b", r"\bclimb", r"\bhigher\b", r"\bpositive\b", r"\bsuccess", r"\bwin[s]?\b",
          r"\bbuy rating", r"\bhike[sd]? (price target|PT)", r"\bbullish\b", r"\bexceed", r"\bsuperior\b", r"\bsupera\b",
          r"\bon track\b", r"\bon schedule\b", r"上调", r"大涨", r"获批", r"超预期", r"利好", r"\bstijgt\b")
NEG = _rx(r"\bmiss(es|ed)?\b", r"\bcuts?\b", r"\blowers?\b", r"\blowered\b", r"\bdowngrade", r"\bunderperform\b",
          r"\bunderweight\b", r"\breject", r"\bdelay", r"\bpostpone", r"\bpushed back\b", r"\bfall[s]?\b", r"\bfell\b",
          r"\bdrop", r"\bslump", r"\bplunge", r"\btumble", r"\bsink", r"\bslide[s]?\b", r"\bslid\b", r"\blower\b",
          r"\bweak", r"\bdisappoint", r"\bwarn", r"\blawsuit", r"\bprobe\b", r"\bban\b", r"\bbanned\b", r"\bblock",
          r"\brestrict", r"\bcurb", r"\bfail", r"\bhalt", r"\brecall", r"\bconcern", r"\bbearish\b", r"\bsell rating",
          r"\bloss(es)?\b(?!.*weight)", r"\bdeclin", r"下调", r"大跌", r"跳票", r"延期", r"禁令", r"利空", r"\bdaalt\b")


FRANCHISE = {"TTWO": _rx(r"\bGTA\b", r"\bGrand Theft Auto\b", r"\bRockstar\b", r"\bRed Dead\b", r"侠盗猎车", r"R星")}


# sector-specific categories only make sense for the matching target
TARGET_ONLY = {"drug_pricing_policy": {"LLY"}, "clinical_trial": {"LLY"}, "export_controls_china": {"ASML"}}


def classify(title, ticker=None):
    t = title or ""
    cats = [name for name, rx in RULES if rx.search(t)
            and (ticker is None or name not in TARGET_ONLY or ticker in TARGET_ONLY[name])]
    if "patent_ip" in cats:               # "Patent Application Approval Process" is not a regulatory approval
        cats = [c for c in cats if c != "regulatory_approval"]
    if not cats and ticker in FRANCHISE and FRANCHISE[ticker].search(t):
        cats = ["franchise_buzz"]          # general GTA/Rockstar coverage with no harder hook
    return cats or ["other"]


def sentiment(title):
    t = title or ""
    p, n = len(POS.findall(t)), len(NEG.findall(t))
    return 1 if p > n else (-1 if n > p else 0)


CATEGORIES = [r[0] for r in RULES] + ["franchise_buzz", "other"]
