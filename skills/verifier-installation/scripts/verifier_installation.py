"""Étape 0 de la boucle complète : tout ce que le workflow va appeler répond-il sur ce poste ?

La liste n'est jamais tapée : elle se calcule depuis les `workflow.json` des routeurs de la boucle
(compétences, tâches, renvois `/commande` cités dans les règles), puis chaque nom est cherché là où
Claude Code le chargerait :

- un nom nu (`capitaliser`) : `<config>/skills/<nom>/SKILL.md`, puis `<projet>/.claude/skills/<nom>/` ;
- un nom de plugin (`engineering:testing-strategy`) : le plugin installé (`installed_plugins.json`),
  puis `skills/<compétence>/SKILL.md` ou `commands/<compétence>.md` dans son dossier d'installation.

Pour un manque, le script donne le geste exact (`/plugin marketplace add …` puis `/plugin install …`),
calculé depuis les catalogues connus. Pour un plugin maison installé depuis GitHub, il compare le
commit installé au dernier commit du dépôt : un plugin en retard se dit aussi.

Usage :
    py -X utf8 verifier_installation.py                 # la boucle complète, sur ce poste
    py -X utf8 verifier_installation.py --json          # pour un agent
    py -X utf8 verifier_installation.py --config <dir>  # un autre dossier de configuration
    py -X utf8 verifier_installation.py --hors-ligne    # sans comparer les commits

Code de sortie : 0 tout répond ; 1 au moins un manque ; 2 la liste n'a pas pu se calculer.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

# Les routeurs que la boucle complète enchaîne, dans son ordre. Les workflow.json se lisent chez eux.
ROUTEURS_DE_LA_BOUCLE = [
    "router-implementer-l-ia-en-entreprise",  # la porte de la boucle
    "router-conseiller-une-mission-ia",        # étape « Trouver les opportunités »
    "router-entretenir-son-systeme",           # étape « Cartographier et nettoyer »
]
# Le routeur du System Pack n'a pas de workflow.json : ses cinq propriétaires sont écrits dans sa carte.
COMPETENCES_SANS_WORKFLOW = {
    "router-entretenir-son-systeme": [
        "capitaliser", "clean-rules-cleanup", "optimise-systeme", "skill-quality-guard", "propage-systeme",
    ],
}
# Fournis par Claude Code ou par l'application de bureau, sans installation : l'agent les confirme dans sa liste.
FOURNIS_PAR_CLAUDE = {"anthropic-skills", "claude-api", "init", "security-review", "loop", "schedule",
                      "code-review", "simplify", "run", "update-config"}
RENVOI = re.compile(r"`/([a-z0-9][a-z0-9:-]+)`")


def dossier_config(option: str | None) -> Path:
    if option:
        return Path(option).expanduser()
    if os.environ.get("CLAUDE_CONFIG_DIR"):
        return Path(os.environ["CLAUDE_CONFIG_DIR"]).expanduser()
    return Path.home() / ".claude"


def plugins_installes(config: Path) -> dict[str, dict]:
    """nom du plugin -> {cle, installPath, gitCommitSha, marketplace}."""
    fichier = config / "plugins" / "installed_plugins.json"
    if not fichier.exists():
        return {}
    donnees = json.loads(fichier.read_text(encoding="utf-8"))
    sortie = {}
    for cle, versions in donnees.get("plugins", {}).items():
        if not versions:
            continue
        nom, _, marche = cle.partition("@")
        v = versions[-1]
        sortie[nom] = {"cle": cle, "chemin": Path(v.get("installPath", "")),
                       "commit": v.get("gitCommitSha", ""), "marketplace": marche}
    # Les plugins du compte claude.ai (synchronisés par l'application) : chargés selon le compte actif.
    synchro = config / "plugins" / "synced"
    if synchro.exists():
        for compte in synchro.iterdir():
            manifeste = compte / "manifest.json"
            if not manifeste.exists():
                continue
            for p in json.loads(manifeste.read_text(encoding="utf-8")).get("plugins", []):
                nom = p.get("name", "")
                dossier = next((d for d in compte.iterdir() if d.is_dir() and d.name.split("~")[0] == nom), None)
                if nom and dossier and nom not in sortie:
                    sortie[nom] = {"cle": f"{nom} (compte claude.ai)", "chemin": dossier, "commit": "",
                                   "marketplace": p.get("marketplaceName", ""), "synchro": True}
    return sortie


def plugins_desactives(config: Path, projet: Path) -> set[str]:
    """Les plugins installés mais éteints (`enabledPlugins` à false) : Claude Code ne les charge pas.
    Mesuré le 12/12 : superpowers, agent-skills et champion-kit étaient comptés présents alors qu'éteints."""
    eteints: set[str] = set()
    for f in (config / "settings.json", projet / ".claude" / "settings.json"):
        if f.exists():
            try:
                for cle, actif in json.loads(f.read_text(encoding="utf-8")).get("enabledPlugins", {}).items():
                    if actif is False:
                        eteints.add(cle.partition("@")[0])
                    elif actif is True:
                        eteints.discard(cle.partition("@")[0])
            except json.JSONDecodeError:
                continue
    return eteints


def catalogues(config: Path) -> dict[str, dict]:
    """nom du plugin -> {marketplace, source} d'après les catalogues connus de ce poste."""
    sortie: dict[str, dict] = {}
    connus = config / "plugins" / "known_marketplaces.json"
    sources = json.loads(connus.read_text(encoding="utf-8")) if connus.exists() else {}
    for marche, info in sources.items():
        fichier = config / "plugins" / "marketplaces" / marche / ".claude-plugin" / "marketplace.json"
        if not fichier.exists():
            continue
        try:
            for p in json.loads(fichier.read_text(encoding="utf-8")).get("plugins", []):
                sortie.setdefault(p.get("name", ""), {"marketplace": marche, "source": info.get("source", {})})
        except (json.JSONDecodeError, AttributeError):
            continue
    return sortie


def trouver_routeur(nom: str, config: Path, projet: Path, plugins: dict | None = None) -> Path | None:
    """Une compétence au nom nu : dans la bibliothèque, le projet, ou un plugin installé (chez un client, le pack
    arrive en plugin : ses routeurs ne sont pas dans ~/.claude/skills)."""
    bases = [config / "skills", projet / ".claude" / "skills"]
    bases += [p["chemin"] / "skills" for p in (plugins if plugins is not None else plugins_installes(config)).values()]
    # Dans un pack publié, un routeur perd son préfixe (router-implementer-… devient implementer-…).
    variantes = [nom] + ([nom.removeprefix("router-")] if nom.startswith("router-") else [])
    for base in bases:
        for v in variantes:
            if (base / v / "SKILL.md").exists():
                return base / v
    return None


def noms_du_workflow(chemin: Path) -> dict[str, bool]:
    """nom -> indispensable ? La compétence d'une étape, la première de chaque tâche (« par défaut ») et les
    renvois d'une règle sont indispensables ; les « autres choix » d'une tâche sont facultatifs."""
    d = json.loads(chemin.read_text(encoding="utf-8"))
    noms: dict[str, bool] = {}

    def noter(nom: str, indispensable: bool) -> None:
        if nom:
            noms[nom] = noms.get(nom, False) or indispensable

    for etape in d.get("etapes", []):
        for c in etape.get("competences", []):
            noter(c["nom"], True)
            for n in c.get("dedans", []):
                noter(n, False)
        for t in etape.get("taches", []):
            # Une compétence de projet (`projet`) est privée : retirée de la page publique, jamais installée chez un client.
            publiques = [c for c in t.get("competences", []) if not c.get("projet")]
            for i, c in enumerate(publiques):
                noter(c["nom"], i == 0)
        for n in RENVOI.findall(etape.get("regle", "")):
            noter(n, True)
    return noms


def calculer_liste(config: Path, projet: Path) -> tuple[dict[str, dict], list[str]]:
    """nom -> {appele_par, indispensable} ; et les routeurs introuvables."""
    appels: dict[str, dict] = {}
    absents = []

    def noter(nom: str, par: str, indispensable: bool) -> None:
        a = appels.setdefault(nom, {"appele_par": set(), "indispensable": False})
        a["appele_par"].add(par)
        a["indispensable"] = a["indispensable"] or indispensable

    for routeur in ROUTEURS_DE_LA_BOUCLE:
        noter(routeur, "la boucle", True)
        dossier = trouver_routeur(routeur, config, projet)
        if dossier is None:
            absents.append(routeur)
            continue
        noms = {n: True for n in COMPETENCES_SANS_WORKFLOW.get(routeur, [])}
        wf = dossier / "references" / "workflow.json"
        if wf.exists():
            for n, ind in noms_du_workflow(wf).items():
                noms[n] = noms.get(n, False) or ind
        for n, ind in noms.items():
            noter(n, routeur, ind)
    return appels, absents


def verifier(nom: str, config: Path, projet: Path, plugins: dict) -> dict:
    if nom.partition(":")[0] in FOURNIS_PAR_CLAUDE:
        return {"etat": "ok", "fourni": "Claude Code ou l'application"}
    if ":" in nom:
        plugin, _, comp = nom.partition(":")
        p = plugins.get(plugin)
        if p is None:
            return {"etat": "plugin absent", "plugin": plugin}
        if p.get("eteint"):
            return {"etat": "plugin désactivé", "plugin": plugin}
        racine = p["chemin"]
        if (racine / "skills" / comp / "SKILL.md").exists() or (racine / "commands" / f"{comp}.md").exists():
            return {"etat": "ok", "plugin": plugin, **({"fourni": "compte claude.ai"} if p.get("synchro") else {})}
        return {"etat": "absente du plugin installé", "plugin": plugin}
    if trouver_routeur(nom, config, projet, plugins):
        return {"etat": "ok"}
    return {"etat": "compétence absente"}


def geste(resultat: dict, nom: str, cat: dict) -> str:
    plugin = resultat.get("plugin")
    if resultat["etat"] == "plugin désactivé":
        return f"/plugin enable {plugin} (installé mais éteint dans les réglages)"
    if resultat["etat"] == "absente du plugin installé":
        return f"/plugin marketplace update puis /plugin update {plugin} (la version installée n'a pas « {nom.split(':')[1]} »)"
    if plugin:
        info = cat.get(plugin)
        if not info:
            return f"plugin « {plugin} » introuvable dans les catalogues de ce poste : chercher son dépôt d'origine (catalogue officiel des plugins, GitHub)"
        src = info["source"]
        depot = src.get("repo") or src.get("url") or "?"
        return f"/plugin marketplace add {depot} puis /plugin install {plugin}@{info['marketplace']}"
    return "compétence globale : installer le pack qui la porte, ou la copier dans ~/.claude/skills/ (son dépôt d'origine)"


def plugins_en_retard(plugins: dict, config: Path, utiles: set[str]) -> list[dict]:
    """Seulement pour un catalogue qui ne porte qu'un plugin (un pack maison) : sa tête de dépôt est celle du plugin.
    Dans un catalogue à plusieurs plugins, la tête bouge pour les autres : la comparaison mentirait."""
    par_catalogue: dict[str, int] = {}
    for info in catalogues(config).values():
        par_catalogue[info["marketplace"]] = par_catalogue.get(info["marketplace"], 0) + 1
    connus = config / "plugins" / "known_marketplaces.json"
    sources = json.loads(connus.read_text(encoding="utf-8")) if connus.exists() else {}
    retards = []
    for nom in sorted(utiles):
        p = plugins.get(nom)
        if not p or not p["commit"] or par_catalogue.get(p["marketplace"], 0) != 1:
            continue
        src = sources.get(p["marketplace"], {}).get("source", {})
        url = f"https://github.com/{src['repo']}.git" if src.get("repo") else src.get("url")
        if not url:
            continue
        try:
            sortie = subprocess.run(["git", "ls-remote", url, "HEAD"], capture_output=True, text=True, timeout=20)
        except (OSError, subprocess.TimeoutExpired):
            continue
        tete = sortie.stdout.split()[0] if sortie.stdout.strip() else ""
        if tete and not tete.startswith(p["commit"][:12]) and not p["commit"].startswith(tete[:12]):
            retards.append({"plugin": nom, "installe": p["commit"][:7], "depot": tete[:7],
                            "geste": f"/plugin marketplace update {p['marketplace']} puis /plugin update {nom}"})
    return retards


def perimetre_du_pack(config: Path, projet: Path, plugins: dict) -> dict | None:
    """Ce que la commande d'installation pose : le plugin qui porte la porte de la boucle, plus ses `dependencies`.
    None quand la porte vit dans la bibliothèque locale (poste de l'auteur) : pas de pack à borner."""
    porte = trouver_routeur(ROUTEURS_DE_LA_BOUCLE[0], config, projet, plugins)
    if porte is None:
        return None
    hote = next((n for n, p in plugins.items() if p["chemin"] in porte.parents), None)
    if hote is None:
        return None
    noms = {hote}
    manifeste = plugins[hote]["chemin"] / ".claude-plugin" / "plugin.json"
    if manifeste.exists():
        for d in json.loads(manifeste.read_text(encoding="utf-8")).get("dependencies", []):
            noms.add(d if isinstance(d, str) else d.get("name", ""))
    competences = set()
    for n in noms:
        if n in plugins:
            dossier = plugins[n]["chemin"] / "skills"
            if dossier.exists():
                competences |= {d.name for d in dossier.iterdir() if (d / "SKILL.md").exists()}
    return {"hote": hote, "plugins": noms, "competences": competences}


def borner_au_pack(nom: str, ligne: dict, pack: dict | None) -> None:
    """N'est indispensable que ce que le pack installe ; le reste devient « autre choix » (règle du 12/12).
    Une compétence au nom nu absente du pack (compétence personnelle de l'auteur) n'est jamais requise chez un client.
    Un nom préfixé par un plugin hors du pack, mais dont la compétence est DANS le pack, est un ancien préfixe : défaut."""
    if pack is None or not ligne["indispensable"] or nom in ROUTEURS_DE_LA_BOUCLE:
        return
    prefixe, _, comp = nom.rpartition(":")
    if prefixe:
        if prefixe in pack["plugins"]:
            return
        if comp in pack["competences"]:
            ligne.update(etat="ancien préfixe", geste=f"le workflow doit écrire « {pack['hote']}:{comp} » (le pack la porte sous ce nom)")
            return
        ligne.update(indispensable=False, hors_pack=True)
        return
    if nom not in pack["competences"]:
        ligne.update(indispensable=False, hors_pack=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--config")
    ap.add_argument("--projet", default=".")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--hors-ligne", action="store_true")
    a = ap.parse_args()
    config, projet = dossier_config(a.config), Path(a.projet).resolve()

    appels, absents = calculer_liste(config, projet)
    if len(absents) == len(ROUTEURS_DE_LA_BOUCLE):
        print(f"Aucun routeur de la boucle n'est installé dans {config} : la liste ne peut pas se calculer.")
        print("Geste : installer le pack Conseil IA (/plugin marketplace add Florentmaisoncelle/productivity-consultant-ia"
              " puis /plugin install consultant-ia@consultant-ia).")
        return 2
    plugins, cat = plugins_installes(config), catalogues(config)
    for nom in plugins_desactives(config, projet):
        if nom in plugins:
            plugins[nom]["eteint"] = True
    pack = perimetre_du_pack(config, projet, plugins)
    lignes = []
    for nom in sorted(appels):
        r = verifier(nom, config, projet, plugins)
        r.update(nom=nom, appele_par=sorted(appels[nom]["appele_par"]), indispensable=appels[nom]["indispensable"])
        if r["etat"] != "ok":
            r["geste"] = geste(r, nom, cat)
            borner_au_pack(nom, r, pack)
        lignes.append(r)
    utiles = {n.partition(":")[0] for n in appels if ":" in n}
    retards = [] if a.hors_ligne else plugins_en_retard(plugins, config, utiles)
    manques = [l for l in lignes if l["etat"] != "ok" and l["indispensable"]]
    facultatifs = [l for l in lignes if l["etat"] != "ok" and not l["indispensable"]]

    if a.json:
        print(json.dumps({"config": str(config), "appels": len(lignes), "manques": manques, "facultatifs_absents": facultatifs, "lignes": lignes,
                          "retards": retards, "ok": not manques and not retards}, ensure_ascii=False, indent=1))
    else:
        print(f"Étape 0 · vérifier l'installation ({config})")
        ok = sum(1 for l in lignes if l["etat"] == "ok")
        print(f"{len(lignes)} commandes et compétences appelées par la boucle ; {ok} répondent ; "
              f"{len(manques)} indispensables manquent, {len(facultatifs)} autres choix absents.")
        a_confirmer = [l["nom"] for l in lignes if l.get("fourni")]
        if a_confirmer:
            print(f"  ({len(a_confirmer)} viennent de Claude Code ou du compte claude.ai : l'agent les confirme dans sa propre liste.)")
        for m in manques:
            print(f"  ✗ {m['nom']} — {m['etat']} (appelée par {', '.join(m['appele_par'])})\n      → {m['geste']}")
        if facultatifs:
            print(f"  · Autres choix absents (la boucle tourne sans eux) : {', '.join(f['nom'] for f in facultatifs)}")
        for r in retards:
            print(f"  ⚠ plugin {r['plugin']} en retard : installé {r['installe']}, dépôt {r['depot']}\n      → {r['geste']}")
        if not manques and not retards:
            print("Tout répond : la boucle peut partir.")
    return 1 if manques or retards else 0


if __name__ == "__main__":
    sys.exit(main())
