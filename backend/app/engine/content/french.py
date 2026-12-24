"""French phrases, added to the English patterns in text.py. Accents are optional, because many
emails drop them. Every pattern must run in linear time."""

_YOUR = r"(?:votre|vos|mon|mes|ton|tes|le|la|les|l['’]|notre)"
_STATE = (
    r"(?:suspendu|bloqu[ée]|d[ée]sactiv[ée]|limit[ée]|restreint|r[ée]sili[ée]|supprim[ée]"
    r"|ferm[ée]|verrouill[ée]|interrompu|cl[ôo]tur[ée])e?s?"
)

URGENCY = (
    rf"(?:est|sont|sera|seront|[êe]tre|[ée]t[ée]) (?:\w{{1,20}} ){{0,2}}{_STATE}",
    r"de toute urgence", r"urgentes?", r"dans les (?:plus brefs|meilleurs) d[ée]lais",
    r"(?:sous|dans (?:les )?(?:prochaines )?) ?\d{1,3} ?(?:h|heures?|jours?|minutes?)",
    r"imm[ée]diatement", r"sans d[ée]lai", r"au plus vite",
    r"derni(?:er|[èe]re) (?:rappel|avertissement|relance|avis|notification)", r"mise en demeure",
    r"action (?:imm[ée]diate )?(?:est )?(?:requise|n[ée]cessaire)", r"intervention requise",
    r"(?:activit[ée]|connexion|tentative|transaction|op[ée]ration|acc[èe]s) (?:\w{1,20} ){0,3}"
    r"(?:inhabituel(?:le)?|suspecte?|non autoris[ée]e?|frauduleuse|frauduleux)",
    r"expire(?:ra)? (?:aujourd['’]hui|bient[ôo]t|demain|dans|le|ce soir)",
    r"arrive(?:ra)? [àa] (?:expiration|[ée]ch[ée]ance)",
    r"[ée]viter (?:\S{1,20} ){0,3}(?:suspension|interruption|fermeture|coupure|blocage|p[ée]nalit[ée]s?"
    r"|majoration|perte|r[ée]siliation|poursuites)",
    r"faute de quoi", r"sous peine de", r"pour des raisons de s[ée]curit[ée]",
)  # fmt: skip

CREDENTIALS = (
    r"(?:v[ée]rifi|confirm|valid|actualis|r[ée]activ|d[ée]bloqu|r[ée]gularis|compl[ée]t|s[ée]curis"
    rf"|renouvel|met(?:tre|tez) [àa] jour|restaur)(?:er|ez)? {_YOUR} ?(?:\S{{1,20}} ){{0,2}}"
    r"(?:comptes?|identit[ée]|informations?|coordonn[ée]es|donn[ée]es|mot de passe|identifiants?"
    r"|profil|messagerie|bo[îi]te|carte|moyens? de paiement|acc[èe]s|adresse|dossier|abonnement)",
    r"(?:connect(?:er|ez)|identifi(?:er|ez))[- ]vous (?:[àa]|ici|maintenant|ci-dessous|via|sur|pour)",
    r"(?:se|vous) (?:re)?connecter (?:[àa]|ici|maintenant|ci-dessous|via|sur|pour)",
    r"mot de passe (?:\S{1,60} ){0,4}(?:expire|expirera|expir[ée])",
    r"(?:saisi(?:r|ssez)|entr(?:er|ez)|renseign(?:er|ez)|communiqu(?:er|ez)|transmett(?:re|ez)"
    r"|fourni(?:r|ssez)|indiqu(?:er|ez)) (?:votre|vos) (?:\S{1,20} ){0,2}(?:mot de passe"
    r"|identifiants?|codes?|carte|coordonn[ée]es bancaires|rib|iban|donn[ée]es bancaires)",
    r"num[ée]ro de (?:carte bancaire|s[ée]curit[ée] sociale)",
)  # fmt: skip

DOCUMENT_SENT = (
    r"(?:partag[ée]|envoy[ée]|re[çc]u|transmis|sign[ée]|d[ée]pos[ée]|mis [àa] disposition) (?:\S{1,40} ){0,6}"
    r"(?:documents?|fichiers?|factures?|message vocal|dossier|fax)",
    r"(?:documents?|fichiers?|factures?|message vocal|fax) (?:\S{1,40} ){0,6}"
    r"(?:partag[ée]|envoy[ée]|re[çc]u|transmis|disponible|en attente)e?s?",
    r"nouve(?:au|lle|aux|lles) (?:documents?|messages? voca(?:l|ux)|fax|fichiers?|factures?)",
)  # fmt: skip
DOCUMENT_ATTACHED = (
    r"(?:ci-joint|en pi[èe]ce jointe|joint [àa] ce (?:mail|message|courriel)) (?:\S{1,30} ){0,4}"
    r"(?:documents?|fichiers?|factures?|relev[ée]|re[çc]u|contrat)",
    r"(?:documents?|fichiers?|factures?|relev[ée]|re[çc]u|contrat) (?:\S{1,30} ){0,3}"
    r"(?:ci-jointe?s?|en pi[èe]ce jointe)",
)  # fmt: skip
SCAN_CODE = (
    r"(?:scann|flash)(?:er|ez) (?:\S{1,20} ){0,3}(?:qr|code)",
)  # fmt: skip
DOCUMENT_OPEN = (
    r"(?:consult|ouvr|t[ée]l[ée]charg|visualis|[ée]cout|affich|sign)(?:er|ez|ir) (?:\S{1,20} ){0,3}"
    r"(?:documents?|fichiers?|factures?|messages?|pi[èe]ce jointe|dossier|fax|pdf)",
    r"acc[ée]d(?:er|ez) (?:\S{1,20} ){0,3}(?:documents?|fichiers?|factures?|messages?|dossier)",
)  # fmt: skip

BANK_CHANGE = (
    r"(?:nouve(?:au|l|lle|aux|lles)) (?:rib|iban|coordonn[ée]es bancaires|compte bancaire|domiciliation)",
    r"chang(?:er|[ée]|ement|eons) (?:de |nos |notre |mes |mon |les |du )?(?:\w{1,20} )?"
    r"(?:rib|iban|coordonn[ée]es bancaires|banque|compte bancaire)",
    r"(?:rib|iban|coordonn[ée]es bancaires|compte bancaire) (?:ont|a|est|sont) (?:\w{1,20} ){0,2}"
    r"(?:chang[ée]|modifi[ée]|mis(?:es)? [àa] jour)",
    r"modifi(?:er|cation) (?:\S{1,20} ){0,2}(?:rib|iban|coordonn[ée]es bancaires)",
)  # fmt: skip
PAYMENT = (
    r"virements?", r"factures?", r"paiements?", r"r[èe]glements?", r"salaires?", r"fiche de paie",
)  # fmt: skip
GIFT_CARD = (
    r"cartes?[- ]cadeaux?", r"(?:cartes?|coupons?|tickets?|recharges?) (?:pcs|neosurf|transcash|paysafecard"
    r"|itunes|google play|steam|amazon)",
)  # fmt: skip
REQUEST = (
    r"j['’]ai besoin (?:de|que|d['’])", r"(?:peux|pourrais)[- ]tu", r"(?:pouvez|pourriez)[- ]vous",
    r"(?:es-tu|[êe]tes-vous|tu es|vous [êe]tes) (?:disponible|au bureau|l[àa])",
    r"(?:merci de|veuillez) (?:proc[ée]der|effectuer|traiter|acheter|envoyer|r[ée]gler)",
    r"un (?:petit )?service", r"une t[âa]che",
)  # fmt: skip
SECRECY = (
    r"confidentiel(?:le(?:ment)?)?", r"confidentialit[ée]", r"entre nous", r"discr[èe]t(?:e|ion|ement)?",
    r"en r[ée]union", r"n['’]en parle(?:z|r)?", r"ne (?:le |la |pas )?(?:dites|dis|mentionne[zr]?)",
    r"pas joignable", r"injoignable",
)  # fmt: skip
EXECUTIVE = (
    r"pdg", r"daf", r"direct(?:eur|rice) g[ée]n[ée]rale?", r"direct(?:eur|rice) financi(?:er|[èe]re)",
    r"g[ée]rante?", r"pr[ée]sidente?",
)  # fmt: skip
CALLBACK = (
    r"facture", r"abonnement", r"renouvellement", r"renouvel[ée]", r"num[ée]ro de commande",
    r"d[ée]bit[ée]", r"pr[ée]lev[ée]", r"achat", r"pr[ée]l[èe]vement",
)  # fmt: skip
CALL_US = (
    r"appel(?:er|ez)(?:[- ]nous)? (?:au|le|notre|imm[ée]diatement|vite|\+?\d)",
    r"contact(?:er|ez)(?:[- ]nous)? (?:\w{1,20} ){0,3}au",
    r"(?:service client|assistance|support) (?:au|:)", r"num[ée]ro (?:vert|gratuit)",
)  # fmt: skip
CANCEL = (
    r"annul(?:er|ez|ation)", r"rembours(?:er|ement)", r"contest(?:er|ez|ation)",
    r"si vous n['’](?:[êe]tes|avez) pas", r"si ce n['’]est pas vous",
)  # fmt: skip

GREETING = (
    r"(?:ch(?:er|[èe]re)s?|bonjour)[ ,]{1,3}(?:ch(?:er|[èe]re)s? )?(?:client(?:e|s|es)?|membre|utilisat(?:eur|rice)|abonn[ée]e?"
    r"|usager|adh[ée]rente?|assur[ée]e?|contribuable|b[ée]n[ée]ficiaire|titulaire|internaute)"
)
PHONE = r"(?:\+33 ?|0)[1-9](?:[ .-]?\d{2}){4}"

WORDS = frozenset(
    ["le", "la", "les", "de", "des", "du", "et", "est", "vous", "votre", "vos", "nous", "notre",
     "pour", "dans", "sur", "une", "un", "que", "qui", "ne", "pas", "par", "avec", "au", "ce",
     "cette", "en", "sont", "je", "bonjour", "merci"]
)  # fmt: skip
