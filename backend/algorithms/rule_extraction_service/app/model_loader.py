"""Load the Candidate-Path checkpoint into an inference-ready model.

The lexicon pickles reference ``processors.vocab``/``processors.trie_tree``
class paths, so we register ``candidate_path`` as importable under both
``processors`` and ``models`` aliases before unpickling.
"""

import sys
import types as _types

import torch
from transformers import BertModel, BertTokenizer, BertConfig

from app import config


def _install_package_aliases():
    """Expose candidate_path.models / candidate_path.processors as top-level
    'models' / 'processors' so the copied training code imports unchanged,
    while keeping pickle class paths (processors.vocab etc.) resolvable."""
    package_root = str(config.MODEL_PACKAGE.parent)
    if package_root not in sys.path:
        sys.path.insert(0, package_root)

    # Register candidate_path.models/processors under top-level aliases
    # BEFORE any 'from models...' / 'from processors...' import runs.
    if "processors" not in sys.modules:
        alias = _types.ModuleType("processors")
        alias.__path__ = [str(config.MODEL_PACKAGE / "processors")]
        sys.modules["processors"] = alias
    if "models" not in sys.modules:
        alias = _types.ModuleType("models")
        alias.__path__ = [str(config.MODEL_PACKAGE / "models")]
        sys.modules["models"] = alias


_install_package_aliases()


class ModelRuntime:
    _instance = None

    def __init__(self):
        _install_package_aliases()
        from processors.trie_tree import Trie  # noqa: auto-alias
        from processors.vocab import Vocabulary  # noqa: auto-alias
        from models.path_span_ner import CandidatePathNer

        import pickle

        with open(config.LEXICON_CACHE / "word_vocab.pkl", "rb") as fh:
            self.word_vocab: Vocabulary = pickle.load(fh)
        with open(config.LEXICON_CACHE / "trie_tree.pkl", "rb") as fh:
            self.trie = pickle.load(fh)

        self.tokenizer = BertTokenizer.from_pretrained(str(config.TOKENIZER_DIR), do_lower_case=True)
        # pytorch_model.bin is plain state dict; load manually to avoid
        # transformers 5.x CVE guard on torch.load of .bin files.
        import torch as _torch
        bert = BertModel(BertConfig.from_pretrained(str(config.BERT_CONFIG_DIR)))
        bert_state = _torch.load(
            str(config.BERT_CONFIG_DIR / "pytorch_model.bin"), map_location="cpu", weights_only=True
        )
        bert_result = bert.load_state_dict(bert_state, strict=False)

        # Dimension of trained word embeddings inside the checkpoint.
        ckpt = torch.load(str(config.CHECKPOINT_PATH), map_location="cpu", weights_only=False)
        state_dict = ckpt["state_dict"]
        types = ckpt["types"]
        embed_dim = state_dict["word_embeddings.weight"].shape[1]

        embedding = torch.randn(self.word_vocab.size, embed_dim) * 0.01  # placeholder, overwritten below
        model = CandidatePathNer(
            bert, len(types), embedding,
            config.MAX_SPAN_LENGTH,
            128,   # path_size
            4,     # path_heads
            32,    # relation_size
            6,     # max_path_nodes
            "mean",    # path_mode
            0.2,       # graph_weight
            0.1,       # path_loss_weight
            0.0,       # posterior_weight
            0.2,       # local_weight
            0.1,       # dropout
            1,         # shallow_layer
            "full",    # feature_mode
            "normal",  # query_mode
            config.GRAPH_MODE,
            config.PATH_CHUNK,
            0.0,       # hop_penalty
            False,     # checkpoint_paths
            "single",  # posterior_kind
            0.5,       # entropy_floor
        )
        missing, unexpected = model.load_state_dict(state_dict, strict=False)
        # word_embeddings.weight comes from the checkpoint itself.
        real_missing = [k for k in missing if k != "word_embeddings.weight"]
        if real_missing:
            raise RuntimeError(f"checkpoint missing keys: {real_missing[:8]}")
        allowed_legacy = {"bert.embeddings.position_ids", "bert.embeddings.token_type_ids"}
        real_unexpected = [key for key in unexpected if key not in allowed_legacy]
        if real_unexpected:
            raise RuntimeError(f"checkpoint unexpected keys: {real_unexpected[:8]}")
        self.load_summary = {"checkpoint_keys": len(state_dict), "missing_keys": list(missing),
            "unexpected_keys": list(unexpected), "bert_missing_keys": list(bert_result.missing_keys),
            "bert_unexpected_keys": list(bert_result.unexpected_keys)}

        model.eval()
        self.model = model.to(config.DEVICE)
        self.types = types          # index 0 reserved for 'O'
        self.device = config.DEVICE

    @classmethod
    def instance(cls):
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance
