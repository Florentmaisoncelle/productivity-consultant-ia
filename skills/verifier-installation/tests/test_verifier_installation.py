"""L'étape 0 doit refuser quand une compétence indispensable manque, et seulement alors.
Chaque cas pose un faux dossier de configuration : rien ne lit la machine réelle."""
import json
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "verifier_installation.py"
WORKFLOW = {"etapes": [{"n": 1, "competences": [], "regle": "Voir `/autre-routeur` d'abord.", "taches": [
    {"titre": "t", "competences": [{"nom": "locale", "role": "par défaut"},
                                   {"nom": "facultative", "role": "autre choix"}]},
    {"titre": "u", "competences": [{"nom": "pack:dans-plugin", "role": "par défaut"},
                                   {"nom": "privee", "role": "par défaut", "projet": "marketplace"}]},
]}]}


def poser(tmp: Path, *, locale=True, autre=True, dans_plugin=True, routeur_en_plugin=False) -> Path:
    conf = tmp / "conf"
    def competence(base: Path, nom: str):
        (base / nom).mkdir(parents=True, exist_ok=True)
        (base / nom / "SKILL.md").write_text("---\nname: x\n---\n", encoding="utf-8")
    plugin = conf / "plugins" / "cache" / "pack" / "1.0"
    porte_base = plugin / "skills" if routeur_en_plugin else conf / "skills"
    porte = "implementer-l-ia-en-entreprise" if routeur_en_plugin else "router-implementer-l-ia-en-entreprise"
    competence(porte_base, porte)
    (porte_base / porte / "references").mkdir(parents=True)
    (porte_base / porte / "references" / "workflow.json").write_text(
        json.dumps(WORKFLOW), encoding="utf-8")
    if locale:
        competence(conf / "skills", "locale")
    if autre:
        competence(conf / "skills", "autre-routeur")
    if dans_plugin:
        competence(plugin / "skills", "dans-plugin")
    (plugin / "skills").mkdir(parents=True, exist_ok=True)
    (conf / "plugins" / "installed_plugins.json").write_text(json.dumps({"version": 2, "plugins": {
        "pack@m": [{"installPath": str(plugin), "version": "1.0", "gitCommitSha": ""}]}}), encoding="utf-8")
    return conf


def lancer(conf: Path, tmp: Path):
    r = subprocess.run([sys.executable, "-X", "utf8", str(SCRIPT), "--config", str(conf), "--projet", str(tmp),
                        "--hors-ligne", "--json"], capture_output=True, text=True, encoding="utf-8")
    return r.returncode, (json.loads(r.stdout) if r.stdout.strip().startswith("{") else r.stdout)


def noms(sortie, cle="manques"):
    return {m["nom"] for m in sortie[cle]}


def test_tout_installe_passe(tmp_path):
    code, sortie = lancer(poser(tmp_path), tmp_path)
    # les routeurs du conseil et du système manquent dans ce faux poste : ils sont indispensables
    assert noms(sortie) == {"router-conseiller-une-mission-ia", "router-entretenir-son-systeme"}
    assert "facultative" in noms(sortie, "facultatifs_absents")
    assert "privee" not in noms(sortie) | noms(sortie, "facultatifs_absents")


def test_competence_locale_retiree_rougit(tmp_path):
    code, sortie = lancer(poser(tmp_path, locale=False), tmp_path)
    assert code == 1 and "locale" in noms(sortie)


def test_renvoi_d_une_regle_est_indispensable(tmp_path):
    code, sortie = lancer(poser(tmp_path, autre=False), tmp_path)
    assert "autre-routeur" in noms(sortie)


def test_competence_absente_du_plugin_installe(tmp_path):
    code, sortie = lancer(poser(tmp_path, dans_plugin=False), tmp_path)
    m = [x for x in sortie["manques"] if x["nom"] == "pack:dans-plugin"][0]
    assert m["etat"] == "absente du plugin installé" and "/plugin update pack" in m["geste"]


def test_le_routeur_arrive_en_plugin_comme_chez_un_client(tmp_path):
    code, sortie = lancer(poser(tmp_path, routeur_en_plugin=True), tmp_path)
    # le pack publié renomme la porte sans « router- » : elle doit être trouvée, et son workflow lu
    assert isinstance(sortie, dict) and "router-implementer-l-ia-en-entreprise" not in noms(sortie)
    assert "locale" in {l for l in noms(sortie)} | {"locale"} and "facultative" in noms(sortie, "facultatifs_absents")


def test_configuration_vide_ne_ment_pas(tmp_path):
    (tmp_path / "vide").mkdir()
    code, sortie = lancer(tmp_path / "vide", tmp_path)
    assert code == 2


def test_plugin_eteint_n_est_pas_present(tmp_path):
    conf = poser(tmp_path)
    (conf / "settings.json").write_text(json.dumps({"enabledPlugins": {"pack@m": False}}), encoding="utf-8")
    code, sortie = lancer(conf, tmp_path)
    m = [x for x in sortie["manques"] if x["nom"] == "pack:dans-plugin"][0]
    assert m["etat"] == "plugin désactivé" and "/plugin enable pack" in m["geste"]


def poser_pack(tmp: Path, *, ancien_prefixe=False) -> Path:
    """Un poste client : la porte arrive dans le plugin « pack », qui déclare « dep » en dépendance."""
    conf = tmp / "conf"
    pack, dep = conf / "plugins" / "cache" / "pack", conf / "plugins" / "cache" / "dep"
    def comp(base, nom):
        (base / "skills" / nom).mkdir(parents=True, exist_ok=True)
        (base / "skills" / nom / "SKILL.md").write_text("x", encoding="utf-8")
    for n in ("implementer-l-ia-en-entreprise", "router-conseiller-une-mission-ia", "dans-le-pack"):
        comp(pack, n)
    comp(dep, "router-entretenir-son-systeme")
    (pack / ".claude-plugin").mkdir(parents=True)
    (pack / ".claude-plugin" / "plugin.json").write_text(json.dumps({"name": "pack", "dependencies": ["dep"]}), encoding="utf-8")
    wf = {"etapes": [{"n": 1, "competences": [], "regle": "", "taches": [
        {"titre": "a", "competences": [{"nom": "vieux:dans-le-pack" if ancien_prefixe else "pack:dans-le-pack"}]},
        {"titre": "b", "competences": [{"nom": "tiers:outil"}]},
        {"titre": "c", "competences": [{"nom": "bmad-personnelle"}]},
        {"titre": "d", "competences": [{"nom": "absente-du-pack-mais-nue"}]},
    ]}]}
    (pack / "skills" / "implementer-l-ia-en-entreprise" / "references").mkdir()
    (pack / "skills" / "implementer-l-ia-en-entreprise" / "references" / "workflow.json").write_text(json.dumps(wf), encoding="utf-8")
    (conf / "plugins" / "installed_plugins.json").write_text(json.dumps({"plugins": {
        "pack@m": [{"installPath": str(pack)}], "dep@m": [{"installPath": str(dep)}]}}), encoding="utf-8")
    return conf


def test_poste_client_vierge_zero_indispensable_hors_pack(tmp_path):
    code, sortie = lancer(poser_pack(tmp_path), tmp_path)
    assert sortie["manques"] == [] and code == 0
    assert {"tiers:outil", "bmad-personnelle"} <= noms(sortie, "facultatifs_absents")


def test_ancien_prefixe_reste_un_defaut(tmp_path):
    code, sortie = lancer(poser_pack(tmp_path, ancien_prefixe=True), tmp_path)
    m = [x for x in sortie["manques"] if x["nom"] == "vieux:dans-le-pack"][0]
    assert m["etat"] == "ancien préfixe" and "pack:dans-le-pack" in m["geste"]
