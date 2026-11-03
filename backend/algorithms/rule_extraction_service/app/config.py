"""Service configuration: artifact paths and inference parameters."""

import os
from pathlib import Path

SERVICE_ROOT = Path(__file__).resolve().parent.parent
ARTIFACTS = SERVICE_ROOT / "artifacts"
MODEL_PACKAGE = SERVICE_ROOT / "candidate_path"

CHECKPOINT_PATH = ARTIFACTS / "best.pt"
BERT_CONFIG_DIR = ARTIFACTS / "bert_config"
TOKENIZER_DIR = ARTIFACTS / "tokenizer"
LEXICON_CACHE = ARTIFACTS / "lexicon_cache"

MAX_SEQ_LEN = 150          # training-time max_seq_len (tokens, excluding CLS/SEP)
MAX_SPAN_LENGTH = 16
PATH_CHUNK = 256
GRAPH_MODE = "qkv"
DEVICE = os.environ.get("RULE_EXTRACTION_DEVICE", "cpu")
HOST = os.environ.get("RULE_EXTRACTION_HOST", "127.0.0.1")
PORT = int(os.environ.get("RULE_EXTRACTION_PORT", "5100"))

MANIFEST = {
    "model_name": "candidate-path-full-construction",
    "checkpoint": str(CHECKPOINT_PATH),
    "checkpoint_sha256": "9E535CB14EEF810CC8681A701DEBC77A98E473A9CCEB07E01BF5E790E99A431E",
    "seed": 2026,
    "dev_f1": 0.871007,
    "test_f1": 0.864343,
    "types": ["ACTION", "CONSTRAINT", "OBJECT", "SCENE", "SUBJECT", "TARGET", "TEMP_EXCEPTION"],
    "max_seq_len": MAX_SEQ_LEN,
    "max_span_length": MAX_SPAN_LENGTH,
    "graph_mode": GRAPH_MODE,
    "device": DEVICE,
}
