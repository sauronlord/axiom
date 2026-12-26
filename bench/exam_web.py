"""The questions of bench/exam.py: a blind exam. Whoever changes the engine must not read this file.

Each entry: (searches, facts, right source, pages that prove the facts). A search is words, or (words, role). With roles each fact
belongs to the search in the same place. A proof "...#end=2021-10-31" is a list of figures from the SEC, read for that day only.
"""


def day(y, m, d):
    n = "January February March April May June July August September October November December".split()[m - 1]
    return rf"{y}-{m:02d}-{d:02d}|{n[:3]}\w*\.? 0?{d}(?:st|nd|rd|th)?,? {y}|\b0?{d}(?:st|nd|rd|th)? {n[:3]}\w*,? {y}"


W = "https://en.wikipedia.org/wiki/"
RFC = "https://www.rfc-editor.org/rfc/rfc{}.html"
COURT = r"case\.law|justia|cornell|courtlistener|oyez|loc\.gov|findlaw|supremecourt|casetext|openjurist|archives\.gov"


def roles(ask, source, engineering, finance, security, proofs):
    return ([(ask, "engineering"), (ask, "finance"), (ask, "security")], [engineering, finance, security], source, proofs)


def release(name, when, site, now, before, source, proofs):
    return ([f"newest {name} as of {when} {site}", f"release before the newest {name} as of {when} {site}"], [day(*now), day(*before)], source, proofs)


def filing(ask, cik, tag, end, value, source):
    return ([ask], [value], r"sec\.gov|q4cdn|annualreports|" + source, [f"https://data.sec.gov/api/xbrl/companyconcept/CIK{cik:010d}/us-gaap/{tag}.json#end={end}"])


def rfc(n, ask, *facts):
    return ([f"RFC {n} {ask}"], list(facts), rf"(?i)rfc-?{n}|ietf\.org|rfc-editor", [RFC.format(n)])


EXAM = {
    "role": [
        roles("Twilio Programmable Messaging SMS review", r"twilio", r"(?i)1,?600 characters|\b\d+ (?:MPS|(?:message )?segments? per second)", r"\$0\.00\d+", r"(?i)SOC ?2|ISO(?:/IEC)? 27001|X-Twilio-Signature|HMAC", ["https://www.twilio.com/docs/glossary/what-sms-character-limit", "https://www.twilio.com/en-us/sms/pricing/us", "https://www.twilio.com/docs/usage/security"]),
        roles("Snowflake data warehouse adoption review", r"snowflake", r"(?i)\b(?:16|128) ?MB\b|60-second minimum|minimum of 60 seconds|X-Small \| 1\b", r"(?i)\$\s?\d+(?:\.\d+)?\s?(?:/|per)\s?(?:credit|TB|terabyte)", r"(?i)AES[- ]?256|Tri-Secret|end-to-end encryption", ["https://docs.snowflake.com/en/user-guide/warehouses-overview", "https://docs.snowflake.com/en/user-guide/cost-understanding-overall", "https://docs.snowflake.com/en/user-guide/security-encryption-end-to-end"]),
        roles("Datadog log management purchase review", r"datadog", r"(?i)\b1 ?MB\b|\b5 ?MB\b|1,?000 (?:logs|entries|items)|256 (?:tags|attributes)", r"\$\s?0\.10|\$\s?1\.\d\d", r"(?i)SOC ?2|AES-256|encrypt\w*[^.\n]{0,40}at rest|HIPAA", ["https://docs.datadoghq.com/logs/log_collection/", "https://docs.datadoghq.com/api/latest/logs/", "https://www.datadoghq.com/pricing/", "https://docs.datadoghq.com/data_security/", "https://docs.datadoghq.com/data_security/logs/"]),
        roles("Amazon EFS production review", r"amazon\.com|aws", r"(?i)47\.9 TiB|\b\d+ (?:GiBps|MiBps)|25,000 connections|\b250,000\b|1,000 (?:file systems|access points)", r"(?i)\$\s?0\.\d+[^\n]{0,60}GB|per GB-?month|0\.30", r"(?i)encrypt\w*[^.\n]{0,60}(?:at rest|in transit)", ["https://docs.aws.amazon.com/efs/latest/ug/limits.html", "https://aws.amazon.com/efs/pricing/", "https://docs.aws.amazon.com/efs/latest/ug/encryption.html"]),
        roles("Azure Cosmos DB launch review", r"microsoft|azure", r"(?i)\b2 ?MB\b|10,?000 RU|20 ?GB|5,?000 RU", r"(?i)\$\s?0\.\d+|1,?000 RU/s[^\n]{0,60}25 ?GB|per 100 RU", r"(?i)encrypt\w*[^.\n]{0,60}at rest|customer-managed keys|AES-256", ["https://learn.microsoft.com/en-us/azure/cosmos-db/concepts-limits", "https://azure.microsoft.com/en-us/pricing/details/cosmos-db/autoscale-provisioned/", "https://learn.microsoft.com/en-us/azure/cosmos-db/free-tier", "https://learn.microsoft.com/en-us/azure/cosmos-db/database-encryption-at-rest"]),
        roles("Confluent Cloud Kafka cluster review", r"confluent", r"(?i)\b\d+ (?:MBps|MB/s)|4,?096 partitions|\b(?:8|20) ?MB\b", r"(?i)\$\s?\d+(?:\.\d+)?\s?(?:/|per)\s?\w+", r"(?i)SOC ?2|PCI DSS|encrypt\w*[^.\n]{0,40}at rest|TLS 1\.2", ["https://docs.confluent.io/cloud/current/clusters/cluster-types.html", "https://www.confluent.io/confluent-cloud/pricing/", "https://docs.confluent.io/cloud/current/security/overview.html", "https://www.confluent.io/trust-and-security/"]),
        roles("Auth0 purchase review", r"auth0|okta", r"(?i)\d+ (?:requests per (?:second|minute)|RPS)", r"(?i)\$\s?\d+\s?(?:/|per)\s?mo", r"(?i)SOC ?2|ISO(?:/IEC)? 27001|HIPAA", ["https://auth0.com/docs/troubleshoot/customer-support/operational-policies/rate-limit-policy", "https://auth0.com/pricing", "https://auth0.com/security", "https://auth0.com/docs/secure/data-privacy-and-compliance"]),
        roles("Backblaze B2 cloud storage production review", r"backblaze", r"(?i)\b10 ?TB\b|\b5 ?GB\b|10,?000 parts", r"(?i)\$\s?[67](?:\.\d+)?\s?(?:/|per)\s?TB|\$\s?0\.00[567]", r"(?i)SOC ?2|SSE-B2|SSE-C|AES-?256|object lock", ["https://www.backblaze.com/docs/cloud-storage-large-files", "https://www.backblaze.com/cloud-storage/pricing", "https://www.backblaze.com/docs/cloud-storage-server-side-encryption"]),
        roles("Algolia search service launch review", r"algolia", r"(?i)\b(?:10|100) ?KB\b|10,?000 indexing operations", r"(?i)\$\s?0\.\d+|10,?000 (?:search )?requests", r"(?i)SOC ?2|ISO(?:/IEC)? 27001|secured API keys?|encrypt", ["https://support.algolia.com/hc/en-us/articles/4406981897617-Is-there-a-size-limit-for-my-index-records", "https://www.algolia.com/doc/guides/scaling/algolia-service-limits", "https://www.algolia.com/pricing", "https://www.algolia.com/doc/guides/security/api-keys", "https://www.algolia.com/security"]),
        roles("CircleCI adoption review", r"circleci", r"(?i)\b[135] hours? \(|\b\d+x concurren|\b\d+ vCPUs?|\b[135] hours?[^.\n]{0,40}(?:job|timeout)", r"\$\s?15\b|30,?000 (?:free )?credits", r"(?i)SOC ?2|FedRAMP", ["https://circleci.com/docs/reference/configuration-reference/", "https://circleci.com/pricing/", "https://circleci.com/security/"]),
    ],
    "steps": [
        (["Flatiron Building New York architect", "Flatiron Building architect birth year biography", "Chrysler Building completed year"], ["Burnham", "1846", "1930"], ".", [W + "Flatiron_Building", W + "Daniel_Burnham", W + "Chrysler_Building"]),
        (["Vera C. Rubin Observatory namesake astronomer", "birth year of the astronomer the Vera C. Rubin Observatory is named for", "Arecibo Observatory radio telescope opened year"], [r"Vera (?:C\. |Florence |Cooper )*Rubin", "1928", "1963"], ".", [W + "Vera_Rubin", W + "Arecibo_Observatory"]),
        (["British Museum founder collection", "birth year of the physician whose collection founded the British Museum", "Uffizi Gallery architect"], ["Sloane", "1660", "Vasari"], ".", [W + "British_Museum", W + "Hans_Sloane", W + "Uffizi"]),
        (["Cornell University founder namesake", "birth year of the founder Cornell University is named after", "Johns Hopkins University founded year"], ["Ezra Cornell", "1807", "1876"], ".", [W + "Cornell_University", W + "Ezra_Cornell", W + "Johns_Hopkins_University"]),
        (["aircraft carrier USS Nimitz namesake admiral", "birthplace of the admiral USS Nimitz is named after", "Cutty Sark clipper ship launched year"], [r"Chester (?:W\. |William )?Nimitz", "Fredericksburg", "1869"], ".", [W + "USS_Nimitz", W + "Chester_W._Nimitz", W + "Cutty_Sark"]),
        (["element meitnerium named after physicist", "birth year of the physicist meitnerium is named after", "gallium discovery year chemist"], ["Lise Meitner", "1878", "1875"], ".", [W + "Meitnerium", W + "Lise_Meitner", W + "Gallium"]),
        (["becquerel unit named after physicist", "birth year of the physicist the becquerel unit is named after", "Heinrich Hertz birthplace city"], ["Henri Becquerel", "1852", "Hamburg"], ".", [W + "Becquerel", W + "Henri_Becquerel", W + "Heinrich_Hertz"]),
        (["first woman to win the Fields Medal", "birthplace of the first woman Fields Medal winner", "first Fields Medal awarded year"], ["Mirzakhani", "Tehran", "1936"], ".", [W + "Maryam_Mirzakhani", W + "Fields_Medal"]),
        (["first woman to win the Pritzker Architecture Prize year", "birthplace of the first woman Pritzker Prize winner", "MAXXI museum Rome opened year"], ["Zaha Hadid", "2004", "Baghdad", "2010"], ".", [W + "Zaha_Hadid", W + "MAXXI"]),
        (["first woman to win the Turing Award year", "birth year of the first woman Turing Award winner", "ENIAC publicly unveiled year"], [r"Frances (?:E\. |Elizabeth )?Allen", "2006", "1932", "1946"], ".", [W + "Frances_Allen", W + "ENIAC"]),
        (["Nobel Literature 1993 laureate American novelist", "birthplace of the 1993 Nobel Literature laureate", "novel Beloved published year"], ["Toni Morrison", "Lorain", "1987"], ".", [W + "Toni_Morrison", W + "Beloved_(novel)"]),
        (["Tasmania island named after explorer", "birth year of the explorer Tasmania is named after", "University of Sydney founded year"], ["Abel Tasman", "1603", "1850"], ".", [W + "Tasmania", W + "Abel_Tasman", W + "University_of_Sydney"]),
        (["Nobel Literature 1996 laureate Polish poet", "birth year of the 1996 Nobel Literature laureate", "Jagiellonian University founded year"], ["Szymborska", "1923", "1364"], ".", [W + "Wis%C5%82awa_Szymborska", W + "Jagiellonian_University"]),
        (["Herschel Space Observatory namesake astronomer", "birthplace of the astronomer the Herschel Space Observatory is named after", "Herschel Space Observatory launch year"], ["William Herschel", "Hanover", "2009"], ".", [W + "Herschel_Space_Observatory", W + "William_Herschel"]),
    ],
    "newest": [
        release("Swift language major version", "January 31 2025", "official swift.org blog", (2024, 9, 17), (2024, 3, 5), r"swift\.org", ["https://www.swift.org/blog/announcing-swift-6/", "https://www.swift.org/blog/swift-5.10-released/"]),
        release("OpenSSH release", "January 31 2025", "official openssh.com release notes", (2024, 9, 19), (2024, 7, 1), r"openssh|openbsd|mindrot", ["https://www.openssh.com/releasenotes.html"]),
        release("Julia language minor version", "January 31 2025", "official julialang.org blog", (2024, 10, 8), (2023, 12, 27), r"julialang", ["https://julialang.org/blog/2024/10/julia-1.11-highlights/", "https://julialang.org/blog/2023/12/julia-1.10-highlights/", "https://endoflife.date/julia"]),
        release("FreeBSD release", "January 31 2025", "official freebsd.org announcement", (2024, 12, 3), (2024, 6, 4), r"freebsd\.org", ["https://www.freebsd.org/releases/14.2R/announce/", "https://www.freebsd.org/releases/14.1R/announce/"]),
        release("Linux kernel mainline release", "January 31 2025", "official kernel.org", (2025, 1, 19), (2024, 11, 17), r"kernel\.org|kernelnewbies|lwn\.net|lkml", ["https://kernelnewbies.org/Linux_6.13", "https://kernelnewbies.org/Linux_6.12"]),
        release("Blender release", "January 31 2025", "official blender.org", (2024, 11, 19), (2024, 7, 16), r"blender|endoflife", ["https://www.blender.org/download/releases/", "https://endoflife.date/blender"]),
        release("Godot Engine 4 minor version", "January 31 2025", "official godotengine.org blog", (2024, 8, 15), (2023, 11, 30), r"godotengine", ["https://godotengine.org/download/archive/4.3-stable/", "https://godotengine.org/article/godot-4-2-arrives-in-style/"]),
        (["newest edition of the OWASP Top Ten as of June 2024 official", "edition before the newest OWASP Top Ten as of June 2024 official"], [r"(?i)top[ -](?:10|ten)[^\n]{0,25}2021|2021[^\n]{0,25}top[ -](?:10|ten)", r"(?i)top[ -](?:10|ten)[^\n]{0,25}2017|2017[^\n]{0,25}top[ -](?:10|ten)"], r"owasp", ["https://owasp.org/www-project-top-ten/", "https://owasp.org/Top10/2021/A00_2021_Introduction/"]),
    ],
    "claim": [
        rfc(8200, "IPv6 minimum link MTU octets", r"1280\s+octets"),
        rfc(4253, "SSH recommended rekey after how much data or time", r"gigabyte", r"hour"),
        rfc(7208, "SPF maximum number of DNS lookups per check", r"terms\s+to\s+10\b"),
        (["Chimel v. California 395 U.S. 752 (1969) opinion search incident to arrest area"], [r"within\s+his\s+immediate\s+control|gain\s+possession\s+of\s+a\s+weapon"], COURT, ["https://www.law.cornell.edu/supremecourt/text/395/752"]),
        (["United States v. Nixon 418 U.S. 683 (1974) opinion executive privilege generalized interest confidentiality"], [r"generalized\s+(?:interest\s+in\s+confidentiality|assertion\s+of\s+privilege)"], COURT, ["https://www.law.cornell.edu/supremecourt/text/418/683"]),
        (["WCAG 2.2 success criterion target size minimum CSS pixels"], [r"(?i)24 by 24"], r"w3\.org", ["https://www.w3.org/TR/WCAG22/"]),
        (["\"Batch Normalization: Accelerating Deep Network Training\" ImageNet ensemble top-5 error"], [r"4\.(?:9|8)\d?\s*%"], r"1502\.03167|arxiv|mlr\.press", ["https://arxiv.org/pdf/1502.03167"]),
        (["\"MapReduce: Simplified Data Processing on Large Clusters\" cluster machines sort benchmark seconds"], [r"1,?800\s+machines", r"891\s+seconds"], r"google|usenix|osdi", ["https://static.googleusercontent.com/media/research.google.com/en//archive/mapreduce-osdi04.pdf"]),
    ],
    "filing": [
        filing("Deere & Company fiscal 2021 10-K consolidated balance sheet total assets October 31 2021", 315189, "Assets", "2021-10-31", "84,114", "deere"),
        filing("Johnson & Johnson 2020 10-K consolidated balance sheets goodwill January 3 2021", 200406, "Goodwill", "2021-01-03", "36,393", "jnj"),
        filing("Kroger fiscal 2021 10-K consolidated balance sheets total assets January 29 2022", 56873, "Assets", "2022-01-29", "49,086", "kroger"),
        filing("Honeywell 2019 10-K consolidated balance sheet goodwill December 31 2019", 773840, "Goodwill", "2019-12-31", "15,563", "honeywell"),
        filing("Moderna 2021 10-K consolidated balance sheets inventory December 31 2021", 1682852, "InventoryNet", "2021-12-31", "1,441", "moderna"),
        filing("Ford Motor Company 2022 10-K consolidated balance sheets total assets December 31 2022", 37996, "Assets", "2022-12-31", "255,884", "ford"),
    ],
    "table": [
        (["1984 Los Angeles Summer Olympics medal table New Zealand gold silver bronze"], [r"New Zealand[^\n]*\| 8 \| 1 \| 2"], "1984|olympic", [W + "1984_Summer_Olympics_medal_table"]),
        (["2002 FIFA World Cup final standings Turkey goals for goals against"], [r"Turkey[^\n]*\| 10 \| 6"], "2002|fifa", [W + "2002_FIFA_World_Cup"]),
        (["1980 United States census population by state Florida"], ["9,746,(?:324|961)"], "census", [W + "1980_United_States_census"]),
        (["ISO 4217 currency codes table Icelandic krona numeric code"], [r"ISK[^\n]*352|352[^\n]*ISK"], "4217|iso|six-group", [W + "ISO_4217"]),
        (["IANA ICMP type numbers registry Time Exceeded type"], [r"\b11\b[^\n]*Time Exceeded"], r"iana\.org", ["https://www.iana.org/assignments/icmp-parameters/icmp-parameters.xhtml"]),
        (["1998 Nagano Winter Olympics medal table South Korea gold silver bronze"], [r"South Korea[^\n]*\| 3 \| 1 \| 2"], "1998|olympic", [W + "1998_Winter_Olympics_medal_table"]),
    ],
    "contrast": [
        (["localStorage versus sessionStorage when data is cleared MDN"], [r"(?i)no expiration", r"(?i)session ends|(?:tab|window) is closed|page session"], r"mozilla\.org", ["https://developer.mozilla.org/en-US/docs/Web/API/Window/localStorage", "https://developer.mozilla.org/en-US/docs/Web/API/Web_Storage_API"]),
        (["PostgreSQL TRUNCATE versus DELETE table scan disk space reclaim documentation"], [r"(?i)does not (?:actually )?scan", r"(?i)reclaims disk space"], r"postgresql\.org", ["https://www.postgresql.org/docs/current/sql-truncate.html"]),
        (["git reset --soft versus --hard index working tree documentation"], [r"--soft\W+(?:Leave your working tree|Does not touch)", r"--hard\W+(?:Overwrite all|Resets the index)"], r"git-scm|kernel\.org", ["https://git-scm.com/docs/git-reset"]),
        (["systemd timer OnBootSec versus OnUnitActiveSec difference manual"], [r"(?i)booted up", r"(?i)last activated"], r"freedesktop|man7|systemd|debian|archlinux", ["https://www.freedesktop.org/software/systemd/man/latest/systemd.timer.html", "https://man7.org/linux/man-pages/man5/systemd.timer.5.html"]),
    ],
    "everyday": [
        (["safe internal temperature for cooked chicken USDA"], [r"165"], r"usda\.gov|foodsafety\.gov|fda\.gov|cdc\.gov", ["https://www.cdc.gov/food-safety/prevention/index.html"]),
        (["how many hours of sleep do adults need per night"], [r"(?i)\b7(?:\s?(?:-|–|to)\s?\d)? (?:or more )?hours|seven (?:or more )?hours|at least (?:7|seven)"], r"cdc\.gov|nih\.gov|aasm|sleepfoundation|thensf", ["https://www.cdc.gov/sleep/about/index.html"]),
        (["how often should smoke alarms be replaced"], [r"(?i)10 years|ten years"], r"usfa|fema\.gov|nfpa|redcross|ready\.gov|cpsc", ["https://www.usfa.fema.gov/prevention/home-fires/prepare-for-fire/smoke-alarms/"]),
        (["at what temperature should a refrigerator be kept food safety"], [r"40\s?(?:°|º|degrees|F)"], r"usda\.gov|foodsafety\.gov|fda\.gov|cdc\.gov", ["https://www.fda.gov/consumers/consumer-updates/are-you-storing-food-safely"]),
    ],
}
