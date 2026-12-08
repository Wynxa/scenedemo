"""Text -> entities prediction using the loaded Candidate-Path model."""

import torch

from app import config
from app.model_loader import ModelRuntime
from processors.path_graph import build_graph


def predict_text(text: str, trace: bool = False) -> dict:
    runtime = ModelRuntime.instance()
    model = runtime.model
    tokenizer = runtime.tokenizer
    trie = runtime.trie
    vocab = runtime.word_vocab
    types = runtime.types

    full = list(text)
    tokens = full[: config.MAX_SEQ_LEN]
    graph = build_graph(full, trie, character_count=len(tokens))
    word_ids = [vocab.convert_token_to_id(n["word"]) for n in graph["nodes"]]

    values = [tokenizer.cls_token_id] + tokenizer.convert_tokens_to_ids(tokens) + [tokenizer.sep_token_id]
    input_ids = torch.tensor([values], dtype=torch.long)
    attention_mask = torch.ones_like(input_ids)

    with torch.no_grad():
        output = model(
            input_ids=input_ids.to(config.DEVICE),
            attention_mask=attention_mask.to(config.DEVICE),
            lengths=[len(tokens)],
            graphs=[graph],
            word_ids=[word_ids],
            trace_paths=trace,
        )
        pred = model.crf.decode(output["joint"], output["valid"], output["lengths"])

    spans = pred[0] if pred else []
    entities = []
    for start, end, type_id in spans:
        entities.append({
            "start": int(start),
            "end": int(end),
            "text": text[start:end + 1],
            "type": types[type_id - 1],
            "has_candidate_path": bool(output["has_path"][0, start, end - start]),
        })

    truncated = len(full) > len(tokens)
    return {
        "text": text,
        "entities": entities,
        "warnings": (
            [f"text truncated from {len(full)} to {len(tokens)} tokens"] if truncated else []
        ),
        "model": {
            "name": config.MANIFEST["model_name"],
            "seed": config.MANIFEST["seed"],
            "checkpoint_sha256": config.MANIFEST["checkpoint_sha256"],
        },
    }
