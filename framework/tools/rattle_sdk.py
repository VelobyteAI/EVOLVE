import argparse
import json
import shutil
from pathlib import Path

from evolve.formal.rattle import REVISION, STAGES, inventory
from evolve.library.data import canonical, digest, require


def recipe(graph):
    actions = {
        row["arguments"][1]: row
        for row in graph["actions"]
        if row["arguments"][2:4] == ["--crate-name", "candidate"] and row["arguments"][1] in STAGES
    }
    commands = [actions[s]["arguments"][1:] for s in STAGES]
    require({"--whole-program", "--no-fallback", "-O3"} <= set(commands[-1]), "Proof mode required")
    nodes = {p["id"]: p for p in graph["pathFragments"]}

    def path(k):
        p = nodes[k]
        return (path(p["parentId"]) + "/" if "parentId" in p else "") + p["label"]

    paths = {row["id"]: path(row["pathFragmentId"]) for row in graph["artifacts"]}
    groups = {row["id"]: row for row in graph["depSetOfFiles"]}
    seen = set()

    def visit(k):
        if k not in seen:
            seen.add(k)
            for parent in groups[k].get("transitiveDepSetIds", []):
                visit(parent)

    for a in actions.values():
        for k in a["inputDepSetIds"]:
            visit(k)
    files = {paths[n] for k in seen for n in groups[k].get("directArtifactIds", [])}
    return commands, sorted(files)


def export(source, compiler, graph, output):
    output.mkdir(parents=True, exist_ok=False)
    commands, files = recipe(json.loads(graph.read_bytes()))
    shutil.copyfile(compiler, output / "rattle")
    (output / "rattle").chmod(0o555)
    for item in files:
        if "external/rattle+" not in item and not item.startswith("external/"):
            continue
        require(not Path(item).is_absolute() and ".." not in Path(item).parts, "Unexpected path")
        src, dest = source / item, output / item
        if src.is_dir():
            shutil.copytree(src, dest, dirs_exist_ok=True)
        else:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest)
    manifest = canonical(dict(revision=REVISION, actions=commands, files=inventory(output)))
    (output / "release.json").write_bytes(manifest)
    print(f"EVOLVE_RATTLE_SDK_ID={digest(manifest)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for key in ("source", "compiler", "graph", "output"):
        parser.add_argument(key, type=Path)
    export(**vars(parser.parse_args()))
