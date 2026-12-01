"""Generátor variant skillů z plugins/ nad MCP SLV (Salvia), skillem e-Sbírka a MCP Sagasu.

Cíle (registr TARGETS na konci souboru):
  slv     Claude Code. Zdroj: větev main (plugins/*/skills/*/SKILL.md pro CODEXIS AI). Mění jen větu o CODEXIS
          v popisech, oddíl „Výhradní zdrojový režim“, oddíl „### 2a.“ a zbylé zmínky o CODEXIS v těle.
          Výstup: větev slv-esbirka-sagasu.
  lawoss  LAWOSS. Zdroj: hotový výstup cíle slv (origin/slv-esbirka-sagasu). Odvozuje se textovými náhradami
          v SKILL.md a dokumentaci, úpravou manifestů a README; plugin lhutnik se vynechá. Výstup: větev lawoss.
          Skript esbirka.py dostává pořadí hledání klíče ESBIRKA_ENV_FILE, ~/.config/esbirka/esbirka.env,
          ~/.claude/esbirka.env jako textovou náhradu (viz ESBIRKA_PY_SUBS), takže cíl slv zůstává beze změny.
Zbytek metodiky zůstává 1:1 se zdrojem.

Spuštění: python3 slv/build.py [--target slv|lawoss] [--check] [--out DIR]
  --check  vygeneruje výstup do dočasného adresáře a selže, pokud se pracovní strom liší
  --out    zapíše výstup do DIR místo do pracovního stromu
Vzor: cowork-evolio/build.py na větvi cowork-evolio.
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import yaml

ROOT = Path(__file__).resolve().parent.parent
SOURCE_REF = "main"  # zdrojové (CODEXIS) texty skillů
# orchestrátor R10 zatím není na main; až tam bude, položku smaž
EXTRA = {"legal-general-cee": "9921934"}
MARKETPLACE_REF = EXTRA["legal-general-cee"]  # = main + orchestrátor

SECTION_RE = re.compile(r"## Výhradní zdrojový režim.*?(?=^## Pracovní postup)", re.S | re.M)
SECTION_2A_RE = re.compile(r"^### 2a\..*?(?=^### 3\.)", re.S | re.M)
CDX_SENTENCE_RE = re.compile(
    r"\s*(?:Research legal sources|Právní (?:zdroje|rešerše|prameny))[^.;]*CODEXIS[^.;]*[.;]"
)

# Názvy nástrojů Sagasu ověřeny přes tools/list (viz README, oddíl Zdroje)
SAGASU_MAP = 'ekonomický subjekt podle IČO nebo názvu `firma_vyhledat` → `firma_detail` (ARES, jen aktivní; slovenské `firma_sk_vyhledat` → `firma_sk_detail`); výpis z obchodního rejstříku se statutárními orgány, společníky a kapitálem `obchodni_rejstrik`; zaniklé a vymazané osoby `verejny_rejstrik`, angažmá fyzické osoby `verejny_rejstrik_osoba`, angažmá právnické osoby `verejny_rejstrik_angazma_po`; listiny ze sbírky listin a jejich text `sbirka_listin` → `listina_text`; živnosti `zivnostensky_rejstrik`, `zivnostnik_vyhledat`; nespolehlivý plátce DPH a zveřejněné účty `dph_status`; adresa podle RÚIAN `standardizace_adresy`; ID datové schránky `datova_schranka_vyhledat` (nejjistěji podle IČO); advokáti `advokat_cz_vyhledat` → `advokat_cz_detail`; insolvence `insolvence_vyhledat` → `insolvence_detail` (události) → `insolvence_dokument_text`; výpočty `urok_z_prodleni`, `odmena_advokata`, `soudni_poplatek`. Postup je vždy vyhledání → detail → text. Když ARES nic nevrátí, subjekt může být zaniklý — ověř ve `verejny_rejstrik` dřív, než uzavřeš, že neexistuje.'

SOURCE_SECTION = f"""## Zdrojový režim: SLV, e-Sbírka a Sagasu

Právní prameny získávej těmito nástroji v uvedeném pořadí; jiné zdroje jen tehdy, když tyto pramen nemají:

1. **MCP SLV (Salvia)** — česká judikatura a vyhledání předpisu. Indexy `ns` (Nejvyšší soud), `nss` (Nejvyšší správní soud), `us` (Ústavní soud), `justice` (okresní, krajské a vrchní soudy), `isir` (insolvenční rejstřík). Nástroje: `search_decisions`, `search_by_case_number`, `fetch_decision`; předpisy `search_regulations`, `fetch_regulation_info`, `fetch_regulation_text`.
2. **Skill e-Sbírka** (`/esbirka`, skript `scripts/esbirka.py` v adresáři skillu) — úřední znění předpisu účinné k rozhodnému dni (`info --k`, `par --k`, `text`), historie znění (`zneni`), rozdíly mezi zněními (`diff`), novely, přechodná ustanovení a nálezy ÚS (`souvislosti`). Znění citované v odpovědi ber odsud, ne z paměti ani z textu rozhodnutí.
3. **MCP Sagasu** — subjekty, rejstříky a výpočty: {{SAGASU}}
4. Komentáře, literatura a webové zdroje slouží jen jako navigace, nikdy jako citovaná opora; jejich odkazy na normy a rozhodnutí ověř načtením v SLV nebo e-Sbírce.

Výpočty Sagasu (úrok z prodlení, odměna advokáta, soudní poplatek) přeber i s rozpisem a citací předpisu a přepočítej je druhou cestou (např. repo sazba + 8 p. b. = sazba a zpět); nesoulad je chyba. Údaje o právnické osobě do externího dokumentu (název, IČO, sídlo, statutární orgán, způsob jednání) ověř v Sagasu v reálném čase, vymazané osoby vynech; nelze-li ověřit, použij `[DOPLNIT z OR]`. Údaje fyzických osob přebírej jen z listin ve spisu.

Začni skutečným cíleným požadavkem. Výsledek nástroje určuje, zda byl obsah získán. Rozliš prázdný výsledek, odmítnutý přístup (SLV i Sagasu vyžadují přihlášení), nedostupný nástroj a neúplný obsah. Identický neúspěšný dotaz neopakuj bez změny; zkus věcně odůvodněnou alternativu (jiný index, jiný režim hledání, kratší dotaz), pak mezeru přesně označ `[DOPLNIT]`. Nikdy ji nepřekryj pamětí nebo údajně provedeným ověřením. Znění, soud, spisovou značku a datum přebírej jen z načteného zdroje.

Je-li pro dílčí práci použit další agent nebo skill, předej mu výslovně tento zdrojový režim, rozhodné skutky a časové otázky. Vyžádej konkrétní zdrojové pasáže; jeho shrnutí nenahrazuje načtený pramen.

"""

SECTION_2A = """### 2a. Judikatura navázaná na rozhodný paragraf

**Povinný krok:** jakmile máš z kroku 1 a 3 určen rozhodný předpis a paragraf, vyhledej pro každý nosný paragraf rozhodnutí, která ho citují: `search_decisions` s `reg_num`, `reg_year` a `reg_par` (bez dotazu vrátí všechna rozhodnutí citující ustanovení, nejnovější první; s krátkým dotazem je seřadí podle relevance uvnitř této množiny). Fulltext je až druhý krok a slouží k doplnění skutkové shody; nenahrazuje vazbu na paragraf.

1. **Kandidáti:** hledej přes indexy `ns`, `nss` a `us` (podle oboru i `justice`, v insolvenci `isir`) — jedno volání = jeden index. Projdi alespoň prvních 20 kandidátů a relevantní zařaď do výběru. Zvlášť dohledej nejnovější rozhodnutí (`date_from` na poslední roky), aby ti neunikl pozdější vývoj. Druhé ustanovení lze přidat přes `reg_num2`/`reg_year2`/`reg_par2`.
2. **Skutková shoda:** doplň fulltextem. Režim `bm25`: 2–5 výrazných právních pojmů, všechna slova musí v textu být (nula výsledků znamená vypustit slovo, ne absenci judikatury). Režim `knn`: jedna právní otázka formulovaná jako právní věta; víc otázek rozděl do více dotazů. Známou spisovou značku dohledej `search_by_case_number`.
3. **Třídění kandidátů** (před načtením celého textu podle kroku 4):
   - **citační graf:** `fetch_decision` vrací `citedBy` (pozdější rozhodnutí, která ho citují) a `citedCaseLaw`; sleduj `citedBy` 1–2 skoky k nejnovějšímu vyjádření téže právní věty a k případnému odklonu. Chybějící negativní signál nevylučuje pozdější odklon;
   - **sjednocující rozhodnutí:** zjisti, zda k témuž paragrafu a téže otázce existuje pozdější rozhodnutí velkého senátu NS či NSS, stanovisko pléna nebo kolegia, nebo nález pléna ÚS (výsledky s `date_from` z bodu 1 a fulltext `velký senát <právní pojem>`). Rozhodnutí vydané **před** ním použij jen tehdy, když ho sjednocující rozhodnutí výslovně přejímá; jinak ho označ jako překonané nebo neaplikovatelné a uveď proč. Ve zdrojovém přehledu uveď data obou rozhodnutí. Stejně prověř **každý judikát citovaný protistranou**: datum, předpis, k němuž byl vydán (např. obch. zák., ObčZ 1964), a zda nebyl překonán;
   - rozhodnutí publikované v oficiální sbírce má přednost před nepublikovaným rozhodnutím téhož soudu;
   - stanovisko a velký senát > běžný senát; nález ÚS > usnesení ÚS; NS / NSS / ÚS > vrchní > krajský soud;
   - rozhodnutí vydané k jinému znění paragrafu, než je rozhodné podle kroku 3, použij jen po ověření v e-Sbírce (`diff`, `par --k`), že se pravidlo věcně nezměnilo; ustanovení, která rozhodnutí skutečně aplikovalo, jsou v `regulations[]` z `fetch_decision`.
4. Ve zdrojovém přehledu (krok 5) u každého judikátu uveď, zda pochází z vazby na paragraf, nebo z fulltextu. Když vazba na rozhodný paragraf nic nevrací, uveď to a pokračuj fulltextem.
5. **Nerozšiřuj závěr rozhodnutí na otázku, kterou soud neřešil.** Např. rozhodnutí o náležitostech výpovědi neřeší, *kdy* výpověď nabyla účinnosti, a rozhodnutí o povaze lhůty neřeší, na který den připadá její konec; takovou dílčí otázku odpověz samostatně podle zákona a případně další judikatury, jinak ji označ jako neověřenou.

"""

DECDX_EXACT = [
    ("V dokumentovaném členění CODEXIS jsou české předpisy CR, česká judikatura JD, unijní předpisy EU, evropská judikatura ES, slovenské předpisy SK, komentáře COMMENT, literatura LT a vzory VS; globální ALL použij jen k orientaci a poté ověř konkrétní pramen.",
     "Judikaturu hledej v SLV přes indexy `ns`, `nss`, `us`, `justice` a `isir`, předpisy přes `search_regulations` a jejich znění v e-Sbírce; unijní předpisy a judikaturu SDEU a ESLP ověř v oficiálních databázích (EUR-Lex, CURIA, HUDOC)."),
    ("Komentář, literatura a vzor nalezené v CODEXIS slouží jako navigace; jejich odkazy na normy a rozhodnutí ověř samostatným načtením těchto pramenů v CODEXIS.",
     "Komentář, literatura a vzor slouží jako navigace; jejich odkazy na normy a rozhodnutí ověř samostatným načtením těchto pramenů v SLV nebo e-Sbírce."),
]
# pořadí: specifické před obecnými; zachovat velké písmeno na začátku věty
DECDX_RE = [
    (r"výhradně nativním CODEXIS", "nástroji SLV a e-Sbírky"),
    (r"([Vv]) nativním CODEXIS", r"\1 SLV a e-Sbírce"),
    (r"(dostupn\w+) nativně v CODEXIS", r"\1 v SLV nebo e-Sbírce"),
    (r"nativně v CODEXIS", "v SLV nebo e-Sbírce"),
    (r"([Nn])ativním CODEXIS", lambda m: ("N" if m.group(1) == "N" else "n") + "ástroji SLV a e-Sbírky"),
    (r"(pouze|jen) z CODEXIS", r"\1 z SLV a e-Sbírky"),
    (r"(dostupn\w+) v CODEXIS", r"\1 v SLV nebo e-Sbírce"),
    (r"([Vv]) CODEXIS", r"\1 SLV a e-Sbírce"),
    (r"mimo CODEXIS", "mimo SLV a e-Sbírku"),
    (r"\bCODEXIS\b", "SLV a e-Sbírka"),
]


# pasáže orchestrátoru (role, kontrakt delegovaného úkolu, přejímka) — přesné náhrady před obecnými regexy
ORCH_EXACT = [
    (" v aplikaci vm.codexis.ai", ""),
    ("# Všeobecný právní specialista a orchestrátor CODEXIS", "# Všeobecný právní specialista a orchestrátor"),
    ("výhradní zdrojový režim CODEXIS uvedený níže", "zdrojový režim SLV, e-Sbírka a Sagasu uvedený níže"),
    ("Podpůrný `codexis` slouží k dokumentovanému přístupu k nativní právní databázi; `codexis-dane` a `codexis-ucetnictvi` použij podle skutečné dostupnosti a jen pokud dotčený postup zůstává uvnitř téhož CODEXIS.",
     "Zdroje dodává plugin `zdroje-slv`: MCP SLV pro judikaturu a vyhledání předpisů, skill `esbirka` pro úřední znění k rozhodnému dni, MCP Sagasu pro rejstříky, insolvenci, datové schránky a výpočty."),
    ("Konektory k externím rejstříkům či jiným právním databázím, byť jsou v katalogu aplikace, do tohoto zdrojového režimu nepatří. Nepoužívej je jako náhradu CODEXIS.",
     "Jiné právní databáze a webové zdroje do tohoto zdrojového režimu nepatří jako citovaná opora; slouží nejvýš k navigaci."),
    ("„Právní předpisy, judikaturu, komentáře a vzory těž pouze nativním CODEXIS uvnitř vm.codexis.ai. Žádný externí web, rejstřík, databáze, vlastní API klient ani externí fallback, včetně odkazů uvnitř dokumentů. Vestavěný konektor použij jen jeho dokumentovaným rozhraním pro CODEXIS. Nedostupnost přiznej; mezeru nedoplňuj z paměti.“",
     "„Judikaturu a vyhledání předpisů těž z MCP SLV, znění předpisu k rozhodnému dni ze skillu e-Sbírka, údaje o subjektech, insolvenci a výpočty z MCP Sagasu. Web, komentáře a jiné databáze jen k navigaci, nikdy jako citovaná opora, včetně odkazů uvnitř dokumentů. Nevymýšlej názvy nástrojů ani parametry. Nedostupnost přiznej; mezeru nedoplňuj z paměti.“"),
    ("uloženým plným výsledkem CODEXIS; není-li dostupný hlavnímu zpracovateli, načti pramen nativně znovu",
     "uloženým plným výsledkem nástroje; není-li dostupný hlavnímu zpracovateli, načti pramen znovu"),
    ("Nedostupnost CODEXIS pravdivě", "Nedostupnost zdroje pravdivě"),
    ("tohoto senátu z CODEXIS", "tohoto senátu ze SLV"),
]

# manifesty orchestrátoru (plugin.json, marketplace.json)
JSON_EXACT = [
    ("ověří jejich prameny v CODEXIS", "ověří jejich prameny v SLV a e-Sbírce"),
    ("verifies their CODEXIS sources", "verifies their sources in SLV and e-Sbírka"),
    ("overí ich pramene v CODEXIS", "overí ich pramene v SLV a e-Sbírke"),
]


# pravidla z kontroly výstupu (Workflow review-slv-skills, 22. 10. 2026): {target, skills, old, new, reason}
RULES = json.loads((Path(__file__).parent / "rules.json").read_text())
USED = [0] * len(RULES)


def apply_rules(text, slug, targets):
    for i, r in enumerate(RULES):
        if r["target"] in targets and (r["skills"] == "*" or slug in r["skills"].split(",")) and r["old"] in text:
            text = text.replace(r["old"], r["new"])
            USED[i] += 1
    return text


def exact(text, pairs):
    for a, b in pairs:
        text = text.replace(a, b)
    return text


def decodexis(body):
    body, n = SECTION_2A_RE.subn(lambda _: SECTION_2A, body)
    assert n == 1, "oddíl 2a nenalezen"
    for a, b in DECDX_EXACT:
        body = body.replace(a, b)
    for pat, rep in DECDX_RE:
        body = re.sub(pat, rep, body)
    return body


def split(text):
    _, fm, body = text.split("---", 2)
    return fm, body


def git_main(path, ref=SOURCE_REF):
    return subprocess.run(["git", "show", f"{ref}:{path}"], cwd=ROOT, check=True,
                          capture_output=True, text=True).stdout


def strip_cdx_sentence(text):
    # tečka v doméně by větu usekla dřív (aml-compliance: „… výhradně nativním CODEXIS ve vm.codexis.ai.“)
    text, n = CDX_SENTENCE_RE.subn("", text.replace("vm.codexis.ai", "vm_codexis_ai"))
    assert n <= 1, f"věta o CODEXIS nalezena {n}×"
    return text


def build_domain(skill_md, ref=SOURCE_REF):
    slug = skill_md.split("/")[1]
    # pravidla kontroly mají přednost před obecnými náhradami (ověřena proti zdrojovému textu)
    raw = apply_rules(git_main(skill_md, ref), slug, {"ORCH_EXACT", "DECDX_EXACT"})
    fm, body = split(exact(raw, ORCH_EXACT))
    # frontmatter zůstává ve formátu Claude Code; jen bez věty o CODEXIS
    fm = strip_cdx_sentence(fm)
    section = SOURCE_SECTION.replace("{SAGASU}", SAGASU_MAP)
    body, n = SECTION_RE.subn(lambda _: section, body)
    assert n == 1, f"{skill_md}: oddíl zdrojového režimu nalezen {n}×"
    body = decodexis(body)
    body = apply_rules(body, slug, {"SECTION"})
    return "---" + fm + "---" + body


def en_description(text):
    out, n = re.subn(r",? on top of the CODEXIS legal database", " on top of SLV case law, e-Sbírka and Sagasu", text)
    assert n == 1 or "CODEXIS" not in text, f"neznámá věta o CODEXIS: {text}"
    return out


ZDROJE = {
    "name": "zdroje-slv",
    "description": "Legal sources for the Czech practice skills: SLV (Salvia) case law and legislation MCP, Sagasu registries and legal calculators MCP, and the e-Sbírka skill for official statute versions at a given date.",
    "source": "./plugins/zdroje-slv",
    "category": "legal",
    "icon": "./plugins/zdroje-slv/icon.svg",
}


def build_marketplace(out):
    m = json.loads(exact(git_main(".claude-plugin/marketplace.json", MARKETPLACE_REF), JSON_EXACT))
    for p in m["plugins"]:
        p["description"] = en_description(p["description"])
    m["plugins"].insert(0, ZDROJE)
    text = json.dumps(m, ensure_ascii=False, indent=2) + "\n"
    assert not re.search(r"codexis|cdx", text, re.I), "marketplace.json zmiňuje CODEXIS"
    dest = out / ".claude-plugin" / "marketplace.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(text)


def build_slv(target, out):
    assert "__SAGASU_MAP__" not in SAGASU_MAP, "doplň SAGASU_MAP z tools/list"
    paths = subprocess.run(["git", "ls-tree", "-r", "--name-only", target.source_ref, "plugins"], cwd=ROOT,
                           check=True, capture_output=True, text=True).stdout.split()
    n = 0
    paths = [(p, target.source_ref) for p in paths] + [
        (f"plugins/{s}/skills/{s}/SKILL.md", ref) for s, ref in EXTRA.items()]
    for path, ref in sorted(p for p in paths if re.fullmatch(r"plugins/[^/]+/skills/[^/]+/SKILL.md", p[0])):
        slug = path.split("/")[1]
        if slug == "lhutnik":
            continue  # lhůtník CODEXIS nepoužívá, zůstává beze změny
        md = build_domain(path, ref)
        yaml.safe_load(split(md)[0])  # frontmatter musí jít naparsovat
        assert not re.search(r"codexis|cdx", md, re.I), f"{slug}: zbyla zmínka o CODEXIS/cdx"
        (out / path).parent.mkdir(parents=True, exist_ok=True)
        (out / path).write_text(md)
        pj = out / "plugins" / slug / ".claude-plugin" / "plugin.json"
        meta = json.loads(exact(git_main(f"plugins/{slug}/.claude-plugin/plugin.json", ref), JSON_EXACT))
        meta["description"] = en_description(meta["description"])
        text = json.dumps(meta, ensure_ascii=False, indent=2) + "\n"
        assert not re.search(r"codexis|cdx", text, re.I), f"{slug}: plugin.json zmiňuje CODEXIS"
        pj.parent.mkdir(parents=True, exist_ok=True)
        pj.write_text(text)
        icon = out / "plugins" / slug / "icon.svg"
        if not icon.exists():
            icon.write_text(git_main(f"plugins/{slug}/icon.svg", ref))
        n += 1
    unused = [r["old"][:80] for r, n in zip(RULES, USED) if not n]
    assert not unused, f"pravidla bez shody: {unused}"
    build_marketplace(out)
    print(n, "skillů zapsáno do plugins/")


LAWOSS_ZDROJE_UUID = "91100802-dd25-4592-9242-add64572e16f"

LAWOSS_TOOLS_BLOCK = (
    "**Názvy nástrojů.** Nástroje serverů SLV a Sagasu jsou v tomto textu uvedeny holým jménem "
    "(`search_decisions`, `firma_vyhledat`). V LAWOSS jsou nástroje konektorů dostupné uvnitř nástroje `execute`; "
    "server má v názvu `slv`, resp. `sagasu` (např. `…-slv-…`). Pokud přesné jméno neznáš, vyhledej nástroj "
    "podle holého jména v katalogu Code Mode."
)
SOURCE_ANCHOR = "\n\nVýpočty Sagasu (úrok z prodlení"

ZDROJE_I18N = {
    "cs": {
        "displayName": "Zdroje: SLV, e-Sbírka a Sagasu",
        "description": "Prameny pro české právní skilly: judikatura a předpisy ze SLV (Salvia), úřední znění předpisů k rozhodnému dni z e-Sbírky a rejstříky, insolvence a kalkulačky ze Sagasu.",
        "tagLabels": {"legal": "Právo", "czech": "Česko", "sources": "Zdroje"},
    },
    "sk": {
        "displayName": "Zdroje: SLV, e-Sbírka a Sagasu",
        "description": "Pramene pre české právne skilly: judikatúra a predpisy zo SLV (Salvia), úradné znenie predpisov k rozhodnému dňu z e-Sbírky a registre, insolvencie a kalkulačky zo Sagasu.",
        "tagLabels": {"legal": "Právo", "czech": "Česko", "sources": "Zdroje"},
    },
    "en": {
        "displayName": "Sources: SLV, e-Sbírka and Sagasu",
        "description": "Sources for the Czech legal skills: case law and legislation from SLV (Salvia), official statute versions at a given date from e-Sbírka, and registries, insolvency data and calculators from Sagasu.",
        "tagLabels": {"legal": "Law", "czech": "Czech Republic", "sources": "Sources"},
    },
}

LAWOSS_SKILL_SUBS = [
    (SOURCE_ANCHOR, "\n\n" + LAWOSS_TOOLS_BLOCK + SOURCE_ANCHOR),
    ("(`/esbirka` z pluginu", "(skill `esbirka` z pluginu"),
]

ESBIRKA = "plugins/zdroje-slv/skills/esbirka/"
ESBIRKA_PY_SUBS = [
    ("(klíč v ~/.claude/esbirka.env)", "(klíč v env souboru, viz ENV_CANDIDATES)"),
    ('ENV_FILE = os.path.expanduser("~/.claude/esbirka.env")',
     'ENV_CANDIDATES = [\n'
     '    os.path.expanduser(os.environ.get("ESBIRKA_ENV_FILE", "")),\n'
     '    os.path.expanduser("~/.config/esbirka/esbirka.env"),\n'
     '    os.path.expanduser(os.path.join("~", ".claude", "esbirka.env")),\n'
     ']\n'
     'ENV_FILE = next((p for p in ENV_CANDIDATES if p and os.path.exists(p)),\n'
     '                ENV_CANDIDATES[0] or ENV_CANDIDATES[1])'),
]
ESBIRKA_ENV_PATH_SUBS = [
    ("~/.claude/esbirka.env", "~/.config/esbirka/esbirka.env"),
]
LAWOSS_FILE_SUBS = {
    "plugins/legal-general-cee/skills/legal-general-cee/SKILL.md": [
        ("povolávej specializované subagenty nástrojem `Agent`.",
         "povolávej specializované podagenty (task/subagent), pokud to hostitel umí."),
        ("Prohlédni aktuální seznam skillů v systémovém promptu Claude Code a jejich popisy.",
         "Prohlédni aktuální katalog skillů, který hostitel zpřístupňuje, a jejich popisy."),
        ("načti nástrojem `Skill` alespoň příslušný dostupný oborový skill (plugin skill jako `<slug>:<slug>`, "
         "např. `vymahani-pohledavek:vymahani-pohledavek`).",
         "načti alespoň příslušný dostupný oborový skill podle jeho identifikátoru (např. `vymahani-pohledavek`) "
         "způsobem, který hostitel nabízí („načti skill `<slug>`“)."),
        ("použij nástroj `Agent` (subagent).",
         "deleguj na podagenta (task/subagent), pokud to hostitel umí; jinak postupuj sekvenčně podle bodu 6."),
    ],
    ESBIRKA + "SKILL.md": [
        ("`~/.claude/esbirka.env`, řádek `ESBIRKA_API_KEY=…`",
         "soubor z `ESBIRKA_ENV_FILE`, jinak `~/.config/esbirka/esbirka.env`, řádek `ESBIRKA_API_KEY=…`"),
        ("base directory, kterou Claude Code sdělí při načtení skillu", "base directory, kterou hostitel sdělí při načtení skillu"),
        ("Skript používá pouze standardní knihovnu Pythonu 3 – žádné závislosti.\n",
         "Skript používá pouze standardní knihovnu Pythonu 3 – žádné závislosti.\n\n"
         "**Spouštění.** Skript spouštěj nástrojem hostitele pro příkazový řádek: "
         "`python3 <adresář skillu>/scripts/esbirka.py …` (v LAWOSS je to `legalwork_shell`). "
         "Není-li shell dostupný, načti veřejná data přímo z `https://e-sbirka.gov.cz/sbr-cache/...` "
         "(cesty viz `reference/api.md`; v LAWOSS uvnitř nástroje `execute`).\n"),
    ],
    ESBIRKA + "scripts/esbirka.py": ESBIRKA_PY_SUBS,
    ESBIRKA + "AGENTS.md": [
        ("(Claude Code, Codex,", "(LAWOSS, Codex,"),
        ("Klíč čte z `~/.claude/esbirka.env`; není-li,",
         "Klíč čte ze souboru z `ESBIRKA_ENV_FILE`, jinak z `~/.config/esbirka/esbirka.env`; není-li,"),
    ],
    ESBIRKA + "esbirka.env.example": [
        ("#     cp esbirka/esbirka.env.example ~/.claude/esbirka.env",
         "#     mkdir -p ~/.config/esbirka\n#     cp esbirka/esbirka.env.example ~/.config/esbirka/esbirka.env"),
        *ESBIRKA_ENV_PATH_SUBS,
    ],
    ESBIRKA + "README.md": [
        (re.compile(r"## Instalace\n.*?(?=^Požadavky:)", re.S | re.M),
         "## Instalace\n\nV LAWOSS se skill instaluje importem pluginu `zdroje-slv`; skript je pak v `scripts/esbirka.py` "
         "v adresáři skillu a spouští se `python3 <adresář skillu>/scripts/esbirka.py …`.\n\n"),
        ("python3 ~/.claude/esbirka.py", "python3 <adresář skillu>/scripts/esbirka.py"),
        ("$HOME/.claude/esbirka.py", "<adresář skillu>/scripts/esbirka.py"),
        ("/Users/…/.claude/esbirka.env", "/Users/…/.config/esbirka/esbirka.env"),
        ("Klíč uložte do souboru `~/.claude/esbirka.env`:",
         "Klíč uložte do souboru `~/.config/esbirka/esbirka.env` (adresář vytvořte `mkdir -p ~/.config/esbirka`, "
         "jiné umístění určuje proměnná `ESBIRKA_ENV_FILE`):"),
        ("Instrukce pro Claude Code", "Instrukce pro agenta"),
        *ESBIRKA_ENV_PATH_SUBS,
    ],
}

README_IMPORT = """
## Import do LAWOSS

1. V LAWOSS otevřete Nastavení → Integrace a zvolte import z GitHubu.
2. Zadejte URL `https://github.com/LexaurinTheDog/riha-legal-plugins` a ref `lawoss`.
3. Vyberte všech 52 pluginů: `zdroje-slv`, `legal-general-cee` a 50 oborových.
4. Po importu přihlaste konektory `slv` a `sagasu` přes OAuth (Sagasu přes Google účet). SLV má v základu limit volání (viz mcp.slv.cz); Sagasu je od června 2026 zdarma.
5. Volitelný API klíč e-Sbírky patří do souboru `~/.config/esbirka/esbirka.env` (`ESBIRKA_API_KEY=…`, chmod 600) nebo do souboru určeného proměnnou `ESBIRKA_ENV_FILE`. Bez klíče skill používá veřejnou cache portálu.

Nástroje konektorů jsou v LAWOSS dostupné uvnitř nástroje `execute`; skilly je uvádějí holým jménem (`search_decisions`, `firma_vyhledat`).

"""

FORBIDDEN = [
    re.compile(r"codexis|cdx", re.I),
    re.compile(r"~/\.claude"),
    re.compile(r"Claude Code"),
    re.compile(r"@ak-rihova\.cz"),
    re.compile(r"lhutnik"),
]


def apply_subs(text, subs, where):
    for old, new in subs:
        if isinstance(old, re.Pattern):
            text, n = old.subn(lambda _: new, text)
        else:
            n = text.count(old)
            text = text.replace(old, new)
        assert n >= 1, f"{where}: náhrada bez shody: {str(old)[:70]}"
    return text


def sub_once(text, subs, where):
    for old, _ in subs:
        assert text.count(old) == 1, f"{where}: očekáván právě jeden výskyt: {old[:70]!r}"
    return apply_subs(text, subs, where)


def lawoss_readme(text):
    head, sep, rest = text.partition("## Pluginy")
    assert sep, "README: chybí oddíl Pluginy"
    bullets = re.findall(r"^- \*\*.*$", head, re.M)
    assert len(bullets) == 3, f"README: očekávány 3 odrážky zdrojů, nalezeno {len(bullets)}"
    new_head = (
        '<img src="icon.svg" width="56" alt="">\n\n'
        "# riha-legal-plugins — varianta pro LAWOSS\n\n"
        "Marketplace pluginů pro LAWOSS zaměřených na českou advokátní praxi. Tato větev (`lawoss`) obsahuje "
        "**50 oborových právních skillů**, orchestrátor `legal-general-cee` a zdrojový plugin `zdroje-slv`. "
        "Skilly pracují s veřejně dostupnými zdroji:\n\n"
        + "\n".join(bullets)
        + "\n\nVětev generuje `slv/build.py --target lawoss` z větve `slv-esbirka-sagasu`; ruční úpravy v `plugins/` "
        "a v tomto README by další build přepsal. Shodu stromu s generátorem ověří "
        "`python3 slv/build.py --target lawoss --check`.\n"
        + README_IMPORT
    )
    rest, n = re.subn(r"^### `lhutnik`.*?(?=^## )", "", rest, flags=re.S | re.M)
    assert n == 1, "README: oddíl lhutnik nenalezen"
    return new_head + sep + rest


def ordered(meta, first):
    keys = [k for k in first if k in meta]
    return {**{k: meta[k] for k in keys}, **{k: v for k, v in meta.items() if k not in keys}}


PLUGIN_KEY_ORDER = ["uuid", "name", "version", "description", "icon", "author", "keywords", "license", "tags", "i18n", "skills"]


def lawoss_plugin_json(meta):
    meta.get("author", {}).pop("email", None)
    meta["license"] = "Apache-2.0"
    if meta["name"] == "zdroje-slv":
        meta.update(uuid=LAWOSS_ZDROJE_UUID, icon="./icon.svg", tags=["legal", "czech", "sources"], i18n=ZDROJE_I18N)
    return ordered(meta, PLUGIN_KEY_ORDER)


def lawoss_marketplace(m, target):
    m["plugins"] = [p for p in m["plugins"] if p["name"] not in target.exclude_plugins]
    for i, p in enumerate(m["plugins"]):
        if p["name"] == "zdroje-slv":
            m["plugins"][i] = ordered({**p, "uuid": LAWOSS_ZDROJE_UUID, "i18n": ZDROJE_I18N},
                                      ["uuid", "name", "description", "source", "category", "i18n", "icon"])
    return m


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, indent=2) + "\n"


def check_lawoss(out, target):
    text_files = [p for p in out.rglob("*") if p.is_file() and "__pycache__" not in p.parts]
    for f in text_files:
        try:
            txt = f.read_text()
        except UnicodeDecodeError:
            continue
        for rx in FORBIDDEN:
            assert not rx.search(txt), f"{f.relative_to(out)}: zakázaný výraz {rx.pattern!r}"
    skills = sorted(out.glob("plugins/*/skills/*/SKILL.md"))
    for f in skills:
        yaml.safe_load(split(f.read_text())[0])
        if "zdroje-slv" not in f.parts:
            assert f.read_text().count(LAWOSS_TOOLS_BLOCK) == 1, f"{f.relative_to(out)}: blok názvů nástrojů != 1×"
    m = json.loads((out / ".claude-plugin" / "marketplace.json").read_text())
    assert len(m["plugins"]) == target.plugin_count, f"marketplace: {len(m['plugins'])} pluginů"
    for p in m["plugins"]:
        d = out / p["source"]
        assert d.is_dir(), f"marketplace: chybí {p['source']}"
        assert json.loads((d / ".claude-plugin" / "plugin.json").read_text())["name"] == p["name"]
    assert len(skills) == target.plugin_count, f"počet SKILL.md: {len(skills)}"


def build_derived(target, out):
    archive = subprocess.run(["git", "archive", target.source_ref, *target.managed], cwd=ROOT,
                             check=True, capture_output=True).stdout
    subprocess.run(["tar", "-xf", "-", "-C", str(out)], input=archive, check=True)
    for slug in target.exclude_plugins:
        shutil.rmtree(out / "plugins" / slug)
    for f in sorted(out.glob("plugins/*/skills/*/SKILL.md")):
        rel = str(f.relative_to(out))
        txt = f.read_text()
        if "zdroje-slv" not in f.parts:
            txt = sub_once(txt, target.skill_subs, rel)
        f.write_text(txt)
    for rel, subs in target.file_subs.items():
        f = out / rel
        f.write_text(apply_subs(f.read_text(), subs, rel))
    for f in sorted(out.glob("plugins/*/.claude-plugin/plugin.json")):
        f.write_text(dump(target.plugin_json(json.loads(f.read_text()))))
    mp = out / ".claude-plugin" / "marketplace.json"
    mp.write_text(dump(target.marketplace(json.loads(mp.read_text()), target)))
    (out / "README.md").write_text(target.readme((out / "README.md").read_text()))
    check_lawoss(out, target)
    print(len(list(out.glob("plugins/*/skills/*/SKILL.md"))), "skillů odvozeno z", target.source_ref)


@dataclass(frozen=True)
class Target:
    source_ref: str
    build: Callable
    managed: tuple = ("plugins", ".claude-plugin")
    exhaustive: bool = False
    exclude_plugins: frozenset = frozenset()
    skill_subs: tuple = ()
    file_subs: dict = field(default_factory=dict)
    plugin_json: Callable = None
    marketplace: Callable = None
    readme: Callable = None
    plugin_count: int = 0


TARGETS = {
    "slv": Target(source_ref=SOURCE_REF, build=build_slv),
    "lawoss": Target(
        source_ref="origin/slv-esbirka-sagasu",
        build=build_derived,
        managed=("plugins", ".claude-plugin", "README.md"),
        exhaustive=True,
        exclude_plugins=frozenset({"lhutnik"}),
        skill_subs=tuple(LAWOSS_SKILL_SUBS),
        file_subs=LAWOSS_FILE_SUBS,
        plugin_json=lawoss_plugin_json,
        marketplace=lawoss_marketplace,
        readme=lawoss_readme,
        plugin_count=52,
    ),
}


def tracked_files(base, managed):
    for m in managed:
        p = base / m
        for f in ([p] if p.is_file() else sorted(p.rglob("*")) if p.exists() else []):
            if f.is_file() and "__pycache__" not in f.parts:
                yield f.relative_to(base)


def diff_trees(stage, dest, target):
    generated = set(tracked_files(stage, target.managed))
    problems = [f"{f}: {'chybí' if not (dest / f).exists() else 'liší se'}" for f in sorted(generated)
                if not (dest / f).exists() or (dest / f).read_bytes() != (stage / f).read_bytes()]
    if target.exhaustive:
        problems += [f"{f}: navíc" for f in sorted(set(tracked_files(dest, target.managed)) - generated)]
    return problems


def sync(stage, dest, target):
    for f in set(tracked_files(dest, target.managed)) - set(tracked_files(stage, target.managed)):
        (dest / f).unlink()
    for m in target.managed:
        for d in sorted((dest / m).rglob("*"), reverse=True) if (dest / m).is_dir() else []:
            if d.is_dir() and not any(d.iterdir()):
                d.rmdir()
    for f in tracked_files(stage, target.managed):
        (dest / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(stage / f, dest / f)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--target", choices=sorted(TARGETS), default="slv")
    ap.add_argument("--check", action="store_true", help="vygeneruje do dočasného adresáře a selže při rozdílu")
    ap.add_argument("--out", type=Path, help="zapíše výstup do DIR místo do pracovního stromu")
    args = ap.parse_args(argv)
    target = TARGETS[args.target]
    dest = args.out or ROOT
    if args.check:
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp)
            target.build(target, stage)
            problems = diff_trees(stage, dest, target)
        if problems:
            print("\n".join(problems), file=sys.stderr)
            sys.exit(f"--check: {len(problems)} rozdílů proti generátoru ({args.target})")
        print(f"--check: strom odpovídá generátoru ({args.target})")
    elif target.exhaustive:
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp)
            target.build(target, stage)
            sync(stage, dest, target)
    else:
        target.build(target, dest)


if __name__ == "__main__":
    main()
