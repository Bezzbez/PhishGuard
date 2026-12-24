"""Stories that phishing often tells, in English and French.

Real companies tell most of them too, so each is weak evidence alone. It only counts with a way to act
on it that leaves the sender's own domain: a link, a form or a file. Every pattern must run in linear time.
"""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Lure:
    rule_id: str
    label: str
    pattern: re.Pattern[str]
    # Every one of these must appear as well.
    also: tuple[re.Pattern[str], ...] = ()
    needs_way_in: bool = True


def _any(*phrases: str) -> re.Pattern[str]:
    return re.compile((r"\b(?:" + "|".join(phrases) + r")\b").replace(" ", r"\s"), re.IGNORECASE)


_GAP = r"(?:\S{1,30} ){0,4}"

LURES = (
    Lure(
        "content_payment_problem",
        "Payment problem",
        _any(
            rf"(?:payment|transaction|direct debit|renewal|billing) {_GAP}"
            r"(?:failed|declined|rejected|unsuccessful|refused|could not be processed)",
            r"(?:unable|failed|could not|couldn['’]t|were not able|weren['’]t able) (?:to )?(?:\w{1,20} )?"
            r"(?:process|collect|complete|renew|charge|bill) (?:\S{1,20} ){0,3}"
            r"(?:payment|subscription|card|membership|account)",
            r"(?:problem|issue|trouble) with (?:\S{1,20} ){0,3}(?:payment|billing)",
            r"payment method (?:\S{1,20} ){0,3}(?:expired|invalid|declined)",
            rf"(?:paiement|pr[ée]l[èe]vement|r[èe]glement|transaction) {_GAP}"
            r"(?:[ée]chou[ée]|refus[ée]|rejet[ée]|impay[ée]|en attente|en souffrance|n['’]a pas (?:pu|abouti))e?",
            r"(?:[ée]chec|rejet|refus|incident|d[ée]faut|retard) (?:de|du|lors du) (?:\w{1,20} )?"
            r"(?:paiement|pr[ée]l[èe]vement|r[èe]glement)",
            r"(?:n['’]avons pas pu|impossible de) (?:\S{1,20} ){0,2}(?:d[ée]biter|pr[ée]lever|traiter|renouveler)",
            r"factures? (?:\S{1,20} ){0,3}impay[ée]es?", r"amende (?:\S{1,20} ){0,3}(?:impay[ée]e|major[ée]e)",
        ),
    ),
    Lure(
        "content_mailbox_problem",
        "Mailbox problem",
        _any(
            r"storage (?:space |limit |quota )?(?:is |has |was |has been )?(?:\w{1,20} )?(?:full|exceeded|running (?:low|out))",
            rf"(?:mailbox|inbox|quota|e-?mail account|webmail) {_GAP}"
            r"(?:full|exceeded|limit|outdated|upgraded?|deactivated|out of space|running (?:low|out))",
            r"(?:low|insufficient|out of|exceeded|not enough) (?:\S{1,20} ){0,3}(?:storage|mailbox|quota)",
            r"(?:messages|e-?mails|mails) (?:\S{1,30} ){0,4}(?:on hold|held|stuck|pending|quarantined"
            r"|undelivered|blocked|not delivered|delayed)",
            r"(?:held|stuck|quarantined|undelivered|blocked|pending) (?:\w{1,20} ){0,2}(?:messages|e-?mails|mails)",
            rf"(?:bo[îi]te (?:mail|e-?mail|aux lettres|de r[ée]ception)|messagerie|espace de stockage|stockage|quota) {_GAP}"
            r"(?:plein|satur[ée]|satur[ée]e|pleine|atteinte?|d[ée]pass[ée]e?|insuffisant)",
            r"(?:messages|e-?mails|mails|courriels) (?:\S{1,30} ){0,3}(?:en attente|bloqu[ée]s|non (?:livr|distribu)[ée]s|retenus)",
        ),
    ),
    Lure(
        "content_parcel",
        "Delivery story",
        _any(
            rf"(?:package|parcel|shipment|delivery|consignment) {_GAP}"
            r"(?:could not be delivered|not be delivered|on hold|held|suspended|undeliverable|unpaid"
            r"|failed|unsuccessful|awaiting|waiting for)",
            r"(?:customs|redelivery|import|delivery|shipping) (?:fees?|duty|duties|charges?) (?:\S{1,20} ){0,4}"
            r"(?:paid|pay|due|required|unpaid|of|outstanding)",
            r"(?:unable|attempted|failed) (?:to |attempt to )?deliver (?:\S{1,20} ){0,3}(?:package|parcel|shipment|item|order)",
            r"(?:reschedule|confirm) (?:\S{1,20} ){0,2}(?:delivery|shipment|shipping address|delivery address)",
            r"missed (?:your )?delivery",
            r"(?:colis|livraison|envoi|commande) (?:\S{1,30} ){0,5}(?:en attente|en souffrance|bloqu[ée]e?|retenue?"
            r"|suspendue?|n['’]a pas pu|n['’]a pu|non livr[ée]e?|[ée]chou[ée]e?|retourn[ée]e?)",
            r"frais (?:de |d['’])(?:douanes?|livraison|port|exp[ée]dition|d[ée]douanement|affranchissement|r[ée]exp[ée]dition)"
            r" (?:\S{1,20} ){0,4}(?:r[ée]gler|payer|impay[ée]s|dus|s['’][ée]l[èe]vent|de)",
            r"(?:reprogrammer|replanifier|reprogrammez|replanifiez|confirmer|confirmez) (?:\S{1,20} ){0,2}(?:livraison|adresse de livraison)",
        ),
    ),
    Lure(
        "content_wallet",
        "Crypto wallet request",
        _any(
            r"(?:verify|validate|synchroni[sz]e|sync|restore|connect|secure|migrate|reactivate|update|link)"
            r" (?:\w{1,20} ){0,3}(?:crypto )?(?:wallet|ledger|trezor|metamask)",
            r"(?:wallet|ledger|trezor|metamask) (?:\S{1,20} ){0,4}(?:verification|validation|suspended|disabled"
            r"|deactivated|synchroni[sz]ation|restricted|compromised|restored|restoration|expire)",
            r"(?:unverified|unvalidated) (?:\w{1,20} )?wallets?", r"wallets? (?:\w{1,20} ){0,2}(?:not|never) (?:\w{1,20} )?(?:verified|validated)",
            r"portefeuille (?:\S{1,20} ){0,3}(?:pas|non) (?:\S{1,20} )?(?:v[ée]rifi[ée]|valid[ée])",
            r"(?:seed|recovery|secret recovery) phrase", r"digital assets (?:\S{1,20} ){0,4}(?:suspended|lost|at risk|frozen)",
            r"claim (?:\S{1,20} ){0,4}(?:airdrop|tokens|bitcoins?|btc|eth)",
            r"(?:v[ée]rifi|valid|synchronis|restaur|connect|s[ée]curis)(?:er|ez) (?:\S{1,20} ){0,3}(?:portefeuille|wallet|ledger)",
            r"portefeuille (?:\S{1,20} ){0,4}(?:suspendu|bloqu[ée]|d[ée]sactiv[ée]|compromis)",
            r"phrase (?:de r[ée]cup[ée]ration|secr[èe]te|de passe de r[ée]cup[ée]ration)",
        ),
    ),
    Lure(
        "content_complaint",
        "Complaint",
        _any(
            r"complaints? (?:\S{1,20} ){0,4}(?:from|by|about|against|regarding) (?:\S{1,20} ){0,3}"
            r"(?:guests?|customers?|clients?|visitors?|users?|staff|property|hotel|listing|page)",
            r"(?:guest|customer|client|visitor)s?(?:['’]s?)? (?:\S{1,20} ){0,3}(?:complaints?|complained|negative review)",
            r"(?:plaintes?|r[ée]clamations?) (?:\S{1,20} ){0,4}(?:clients?|voyageurs?|visiteurs?|[ée]tablissement|h[ôo]tel)",
        ),
        also=(
            _any(
                r"(?:restrict|suspen|remov|block|disabl|terminat|delist|limit)\w{0,5} (?:\S{1,20} ){0,4}"
                r"(?:access|listing|property|account|page|platform|store)",
                r"(?:listing|property|account|page|store) (?:\S{1,20} ){0,4}(?:restricted|suspended|removed|blocked|disabled|terminated)",
                r"(?:suspen|restrei|bloqu|supprim|retir|limit)\S{0,8} (?:\S{1,20} ){0,4}(?:acc[èe]s|annonce|[ée]tablissement|compte|page|plateforme)",
                r"(?:annonce|[ée]tablissement|compte|page) (?:\S{1,20} ){0,4}(?:suspendue?|bloqu[ée]e?|supprim[ée]e?|retir[ée]e?|d[ée]sactiv[ée]e?)",
            ),
        ),
    ),
    Lure(
        "content_prize",
        "Prize or reward",
        _any(
            r"you(?:['’]ve| have| were| are| are the) (?:been )?(?:\w{1,20} )?(?:selected|chosen|winner)"
            r" (?:\S{1,20} ){0,4}(?:win|receive|reward|prize|gift|winner|exclusive|claim)",
            r"claim (?:your|my|the) (?:\S{1,20} ){0,4}(?:reward|rewards|prize|gift|voucher)",
            r"chance (?:to|of) (?:\w{1,20} )?(?:win|winning|receive|receiving) (?:\S{1,20} ){0,5}",
            r"chance de (?:gagner|remporter|recevoir)",
            r"(?:survey|sweepstakes) (?:\S{1,20} ){0,4}(?:reward|prize|gift)",
            r"vous avez (?:[ée]t[ée] )?(?:s[ée]lectionn[ée]e?|gagn[ée]|remport[ée]|tir[ée]e? au sort)",
            r"(?:r[ée]clam|r[ée]cup[ée]r)(?:er|ez) (?:votre|vos) (?:\S{1,20} ){0,3}(?:cadeaux?|lot|prix|gains?|r[ée]compense)",
        ),
    ),
    Lure(
        "content_advance_fee",
        "Fortune story",
        _any(
            r"next of kin", r"inheritance", r"(?:my|our) late (?:husband|wife|father|client|mother)",
            r"late (?:mr|mrs|engr|dr)\b", r"deceased (?:client|customer|husband|depositor)", r"barrister",
            r"(?:unclaimed|abandoned|dormant) (?:\w{1,20} ){0,2}(?:fund|funds|sum|account|estate|money|inheritance)",
            r"donat(?:e|ing|ion) (?:\S{1,20} ){0,6}(?:to you|charity|orphan\w{0,4}|less privileged)",
            r"(?:terminal|terminally|cancer) (?:\S{1,20} ){0,6}(?:funds?|money|donate|charity)",
            r"(?:come|comes|coming) (?:to you )?as a (?:\w{1,20} )?surprise", r"(?:sick|ill) and dying",
            r"compensation (?:fund|payment)", r"lottery", r"mutual benefit", r"business proposal",
            r"h[ée]ritier", r"h[ée]ritage (?:de|d['’]|non|vacant)", r"(?:l['’]|d['’]|un |votre |mon )h[ée]ritage", r"d[ée]funte?", r"feu (?:m|mr|monsieur|mon mari)\b",
            r"compte dormant", r"fonds non r[ée]clam[ée]s", r"(?:faire|fais) (?:un )?don (?:de|[àa])",
            r"maladie (?:grave|incurable)", r"loterie",
        ),
        also=(
            _any(
                r"(?:million|thousand|hundred)s? (?:\S{1,20} ){0,4}(?:dollars|usd|euros?|pounds|gbp)",
                r"\S{1,20} [$€£] ?\d[\d.,]{5,20}", r"(?:usd|eur|us\$|gbp|euros?) ?\d[\d.,]{4,20}",
                r"\d[\d., ]{4,20}(?:usd|eur|euros?|dollars|millions?)", r"\d[\d.,]{0,6} ?millions?",
                r"(?:huge|large) (?:deposit|sum|amount)",
                r"(?:transfer|release|claim|remit|inherit|donate)\w{0,5} (?:\S{1,20} ){0,4}(?:funds?|money|fortune|estate)",
                r"funds? (?:\S{1,20} ){0,3}(?:transferred|released|claimed|remitted|deposited)",
                r"(?:transf[ée]r|d[ée]bloqu|h[ée]rit|r[ée]clam)\S{0,6} (?:\S{1,20} ){0,4}(?:fonds|argent|fortune)",
            ),
            _any(
                r"(?:contact|reach|write|reply|respond|get back|e-?mail) (?:to )?(?:me|us|him|her|back)", r"your (?:reply|response|full name)",
                r"(?:contact|r[ée]pond|[ée]cri|joign)(?:er|ez|vez|re)?(?:[- ](?:moi|nous))", r"me (?:contacter|r[ée]pondre|joindre)",
                r"re-?confirm (?:\S{1,20} ){0,2}(?:names?|address|details|information)", r"contact person", r"personne [àa] contacter",
                r"votre r[ée]ponse", r"votre nom complet", r"for more (?:details|information)",
            ),
        ),
        needs_way_in=False,
    ),
    Lure(
        "content_extortion",
        "Threat",
        _any(
            r"i am a (?:\w{1,20} )?hacker", r"i(?:['’]ve| have) (?:\w{1,20} )?(?:hacked|infected|cracked|compromised)",
            r"i (?:have |['’]ve )?(?:\w{1,20} )?(?:gained|got|had|have|managed to get) (?:\w{1,20} )?access to your"
            r" (?:\S{1,20} ){0,3}(?:devices?|computer|phone|system|accounts?|e-?mail|webcam|camera)",
            r"(?:computer|device|phone|system) (?:was|is|has been) infected with (?:my|a|our)",
            r"je suis un (?:\w{1,20} )?(?:hacker|pirate)", r"j['’]ai (?:\w{1,20} )?(?:pirat[ée]|infect[ée]|hack[ée])",
            r"j['’]ai (?:\w{1,20} )?(?:eu |obtenu )?acc[èe]s [àa] (?:votre|vos|ton|tes)",
        ),
        also=(
            _any(
                # A colleague who repairs a computer also has access, and may mention the camera.
                r"bitcoins?", r"btc", r"ransom", r"litecoin", r"adult (?:web)?sites?",
                r"porn\w{0,12}", r"ran[çc]on", r"vid[ée]os? intimes?",
            ),
        ),
        needs_way_in=False,
    ),
)  # fmt: skip
