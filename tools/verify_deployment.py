"""Check portable model assets and optionally exercise the real model services."""
from pathlib import Path
import argparse
import hashlib
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def check_assets(verify_hashes=False):
    from app.services.algorithm_runtime import load_algorithm_runtime_config
    runtime = load_algorithm_runtime_config()
    sg = runtime.scene_graph["runtime_config"]["paths"]
    hr = runtime.hazard_reasoning["runtime_config"]
    required = {f"detector.{name}": cfg["weight_path"] for name, cfg in
                runtime.detector["runtime_config"]["models"].items()}
    required.update({f"scene_graph.{name}": sg[name] for name in
                     ("weight_file", "config_file", "dict_file", "conflict_groups_json", "geometry_config_file") if sg.get(name)})
    required["scene_graph.glove"] = str(Path(sg["glove_dir"]) / "glove.6B.300d.pt")
    required.update({f"reasoning.{name}": hr["paths"][name] for name in
                     ("checkpoint", "prototype_inventory", "context_policy")})
    required["reasoning.bert_config"] = str(Path(hr["model"]["pretrained_model"]) / "config.json")
    required["reasoning.bert_vocab"] = str(Path(hr["model"]["pretrained_model"]) / "vocab.txt")
    ner = ROOT / "backend/algorithms/rule_extraction_service/artifacts"
    for name in ("best.pt", "bert_config/pytorch_model.bin", "bert_config/config.json",
                 "tokenizer/vocab.txt", "lexicon_cache/word_vocab.pkl", "lexicon_cache/trie_tree.pkl"):
        required["rule_extraction." + name] = str(ner / name)
    expected = {
        "rule_extraction.best.pt": "9e535cb14eef810cc8681a701debc77a98e473a9cceb07e01bf5e790e99a431e",
    }
    if "r3_shared_4k" in sg["weight_file"]:
        expected["scene_graph.weight_file"] = "d20f4508b65cc439fab123fe1eba2563e99dc79edcd3e4976161ba10aff84217"
    rows=[]
    for name, location in required.items():
        path=Path(location)
        row={"name":name,"path":str(path),"exists":path.is_file(),"bytes":path.stat().st_size if path.is_file() else 0}
        row["ok"]=row["exists"] and row["bytes"]>0
        if verify_hashes and name in expected and row["ok"]:
            digest=hashlib.sha256()
            with path.open("rb") as stream:
                for chunk in iter(lambda:stream.read(8*1024*1024),b""):digest.update(chunk)
            row["sha256"]=digest.hexdigest()
            row["ok"]=row["sha256"]==expected[name]
        rows.append(row)
    return {"ok":all(row["ok"] for row in rows),"files":rows}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hash",action="store_true",help="Verify known checkpoint SHA-256 values")
    parser.add_argument("--image",type=Path,help="Run both detectors, R3 relations and the dual encoder on a real image")
    parser.add_argument("--ner-text",help="Call the running rule extraction service")
    parser.add_argument("--output",type=Path)
    args=parser.parse_args()
    result={"assets":check_assets(args.hash)}
    if result["assets"]["ok"] and args.image:
        from app.services.algorithm_adapters import AlgorithmServiceAdapters
        result["visual_pipeline"]=AlgorithmServiceAdapters().run_full_pipeline(str(args.image.resolve()),args.image.stem)
    if args.ner_text:
        from app.services.rule_extraction_client import predict
        result["rule_extraction"]=predict(args.ner_text)
    result["ok"]=result["assets"]["ok"]
    output=json.dumps(result,ensure_ascii=False,indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True,exist_ok=True)
        args.output.write_text(output,encoding="utf-8")
    print(output)
    return 0 if result["ok"] else 1


if __name__=="__main__":
    raise SystemExit(main())
