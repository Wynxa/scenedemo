"""Efficient span NER with a filtered semi-Markov objective.

The scoring decomposition follows the official Filtered-Semi-Markov-CRF
implementation (Zaratiana et al., 2023): a local span classifier filters
irrelevant spans, a label-dependent global score values retained spans, and
learned label transitions score a non-overlapping span sequence.

The default backend uses a batched, position-indexed global span-set dynamic
program and builds BERT span representations width-by-width using prefix
sums. Its path space contains all non-overlapping retained span sets (plus the
empty set), whereas the reference interval graph contains its maximal
compatible paths. Use ``backend='official'`` when that exact graph-head
semantics is required; it intentionally remains slower.
"""
from __future__ import print_function

import sys
from pathlib import Path

import torch
import torch.nn as nn
import torch.nn.functional as F


def load_official_span_global(implementation_path):
    """Load the reference head for reproducibility comparisons only."""
    if not implementation_path:
        raise RuntimeError('The official backend requires --official-impl-path')
    root = str(Path(implementation_path).resolve())
    if not (Path(root) / 'modules' / 'layers.py').is_file():
        raise RuntimeError('Official Filtered-Semi-Markov-CRF implementation not found: ' + root)
    if root not in sys.path:
        sys.path.insert(0, root)
    try:
        from modules.layers import SpanGlobal
    except ImportError as error:
        raise RuntimeError('Cannot import official Filtered-Semi-Markov-CRF modules from {}: {}. '
                           'Install its dependencies, including networkx.'.format(root, error))
    return SpanGlobal


class BatchedFilteredSemiMarkovCRF(nn.Module):
    """Filtered span scorer with exact non-overlapping-set DP.

    Label 0 is null. Labels 1..num_classes-1 are entity types. The dynamic
    program includes a unique zero-score character skip, so outside text is
    implicit and arbitrary O-region segmentations are not enumerated.
    """

    def __init__(self, hidden_size, num_classes, sample_rate=0.5, transition=True,
                 loss_reduction='sum'):
        super(BatchedFilteredSemiMarkovCRF, self).__init__()
        if num_classes < 2:
            raise ValueError('num_classes must include null plus at least one entity type')
        if sample_rate < 0 or sample_rate > 1:
            raise ValueError('sample_rate must be in [0, 1]')
        if loss_reduction not in ('sum', 'sentence_mean'):
            raise ValueError('loss_reduction must be sum or sentence_mean')
        self.num_classes = int(num_classes)
        self.sample_rate = float(sample_rate)
        self.loss_reduction = loss_reduction
        self.scorer = nn.Linear(hidden_size, self.num_classes * 2)
        transition_value = torch.zeros(self.num_classes + 2, self.num_classes + 2)
        if transition:
            self.transition_score = nn.Parameter(transition_value)
        else:
            self.register_buffer('transition_score', transition_value)

    @property
    def start_index(self):
        return self.num_classes

    @property
    def end_index(self):
        return self.num_classes + 1

    def compute_scores(self, span_rep):
        scores = self.scorer(span_rep)
        local_scores = scores[..., :self.num_classes]
        global_scores = scores[..., self.num_classes:]
        local_labels = local_scores.max(-1)[1]
        return local_scores, global_scores, local_labels

    def _local_loss(self, local_scores, span_labels, valid_mask):
        """Reference-compatible null down-weighting and configurable reduction.

        The official ``down_weight_loss`` sums within a sentence and assigns
        null spans weight ``1 - sample_rate``. ``sum`` reproduces the official
        head. ``sentence_mean`` reproduces the old P7 adapter, which invoked
        the official loss separately for each sentence and then averaged.
        """
        batch = span_labels.size(0)
        losses = F.cross_entropy(local_scores.reshape(-1, self.num_classes),
                                 span_labels.reshape(-1), reduction='none').view(batch, -1)
        target = span_labels.view(batch, -1)
        valid = valid_mask.view(batch, -1).to(dtype=losses.dtype)
        null_weight = 1.0 - self.sample_rate
        weights = torch.where(target.eq(0), losses.new_full(losses.shape, null_weight),
                              losses.new_ones(losses.shape)) * valid
        sentence_losses = (losses * weights).sum(1)
        return sentence_losses.sum() if self.loss_reduction == 'sum' else sentence_losses.mean()

    @staticmethod
    def _overlaps_gold(span_labels, valid_mask):
        """Find overlaps with gold entities without an N-by-N span matrix."""
        batch, length, max_width = span_labels.shape
        device = span_labels.device
        starts = torch.arange(length, device=device).view(1, length, 1).expand(batch, length, max_width)
        widths = torch.arange(1, max_width + 1, device=device).view(1, 1, max_width)
        safe_ends = (starts + widths - 1).clamp(max=max(length - 1, 0))
        gold = span_labels.gt(0) & valid_mask
        difference = torch.zeros(batch, length + 1, device=device, dtype=torch.float32)
        difference.scatter_add_(1, starts.reshape(batch, -1), gold.float().reshape(batch, -1))
        difference.scatter_add_(1, (safe_ends + 1).reshape(batch, -1),
                                -gold.float().reshape(batch, -1))
        token_coverage = difference.cumsum(1)[:, :length].gt(0)
        prefix = torch.cat((torch.zeros(batch, 1, device=device, dtype=torch.long),
                            token_coverage.long().cumsum(1)), dim=1)
        overlap_count = (prefix.gather(1, (safe_ends + 1).reshape(batch, -1)) -
                         prefix.gather(1, starts.reshape(batch, -1)))
        return overlap_count.view(batch, length, max_width).gt(0) & valid_mask

    def _filtered_candidates(self, span_labels, local_labels, valid_mask):
        gold = span_labels.gt(0) & valid_mask
        overlaps_gold = self._overlaps_gold(span_labels, valid_mask)
        has_gold = gold.reshape(gold.size(0), -1).any(1).view(-1, 1, 1)
        predicted_entity = local_labels.gt(0) & valid_mask
        # With entities, retain the official hard negatives that overlap gold.
        # Without entities, retain predicted positives to train the empty set.
        hard_negative = predicted_entity & (overlaps_gold | ~has_gold)
        return gold | hard_negative

    def _log_partition(self, span_scores, span_labels, candidate_mask, lengths):
        """Exact log partition over all non-overlapping retained span sets."""
        span_scores = span_scores.float()
        transition = self.transition_score.float()
        batch, max_length, max_width = span_scores.shape
        state_count = self.num_classes + 1
        negative = span_scores.new_full((batch, state_count), -1e9)
        initial = negative.clone()
        initial[:, self.start_index] = 0.0
        alpha = [initial]

        for end in range(1, max_length + 1):
            current = alpha[end - 1]
            width_count = min(max_width, end)
            width_index = torch.arange(width_count, device=span_scores.device)
            start_index = end - width_index - 1
            previous = torch.stack([alpha[end - width]
                                    for width in range(1, width_count + 1)], dim=1)
            candidate_scores = span_scores[:, start_index, width_index]
            candidate_labels = span_labels[:, start_index, width_index]
            candidates = candidate_mask[:, start_index, width_index]

            trans = transition[:state_count, :self.num_classes][:, candidate_labels]
            trans = trans.permute(1, 2, 0)
            proposals = torch.logsumexp(previous + trans, dim=-1) + candidate_scores
            proposals = proposals.masked_fill(~candidates, -1e9)

            columns = []
            for label in range(self.num_classes):
                values = proposals.masked_fill(candidate_labels.ne(label), -1e9)
                selected = torch.logsumexp(values, dim=1)
                columns.append(torch.logaddexp(current[:, label], selected))
            columns.append(current[:, self.start_index])
            alpha.append(torch.stack(columns, dim=1))

        all_alpha = torch.stack(alpha, dim=1)
        batch_index = torch.arange(batch, device=span_scores.device)
        final = all_alpha[batch_index, lengths.long()]
        return torch.logsumexp(final + transition[:state_count, self.end_index].view(1, -1), dim=1)

    def _gold_score(self, span_scores, span_labels, gold_mask):
        """Score each sentence's ordered gold entity set."""
        span_scores = span_scores.float()
        transition = self.transition_score.float()
        batch, max_length, _ = span_scores.shape
        previous_label = span_labels.new_full((batch,), self.start_index)
        score = span_scores.new_zeros(batch)
        batch_index = torch.arange(batch, device=span_scores.device)

        for start in range(max_length):
            at_start = gold_mask[:, start]
            has_entity = at_start.any(1)
            width_index = at_start.long().argmax(1)
            label = span_labels[batch_index, start, width_index]
            value = span_scores[batch_index, start, width_index]
            addition = transition[previous_label, label] + value
            score = score + torch.where(has_entity, addition, addition.new_zeros(addition.shape))
            previous_label = torch.where(has_entity, label, previous_label)

        return score + transition[previous_label, self.end_index]

    def loss(self, span_rep, span_label, valid_mask, lengths, return_components=False):
        local_scores, global_scores, local_labels = self.compute_scores(span_rep)
        local_loss = self._local_loss(local_scores, span_label, valid_mask)
        candidate_mask = self._filtered_candidates(span_label, local_labels, valid_mask)
        gold_mask = span_label.gt(0) & valid_mask
        # The reference filtered semi-CRF uses the local prediction as the
        # structured label for every retained span, including a gold span.
        # The gold annotation controls path membership, not teacher-forced
        # global labels or transitions.
        structured_labels = local_labels
        structured_scores = global_scores.gather(-1, structured_labels.unsqueeze(-1)).squeeze(-1)
        log_partition = self._log_partition(structured_scores, structured_labels,
                                            candidate_mask, lengths)
        gold_score = self._gold_score(structured_scores, structured_labels, gold_mask)
        sentence_structured_loss = log_partition - gold_score
        structured_loss = (sentence_structured_loss.sum() if self.loss_reduction == 'sum'
                           else sentence_structured_loss.mean())
        total = local_loss + structured_loss
        if return_components:
            return total, {'local_loss': local_loss, 'structured_loss': structured_loss,
                           'retained_span_rate': candidate_mask.float().sum() /
                           valid_mask.float().sum().clamp(min=1.0)}
        return total

    @torch.no_grad()
    def decode(self, span_rep, valid_mask, lengths):
        local_scores, global_scores, labels = self.compute_scores(span_rep)
        del local_scores
        scores = global_scores.gather(-1, labels.unsqueeze(-1)).squeeze(-1)
        candidates = valid_mask & labels.gt(0)
        return self._viterbi_decode(scores, labels, candidates, lengths)

    def _viterbi_decode(self, scores, labels, candidates, lengths):
        """Exact maximum-score non-overlapping span-set decoder."""
        transition = self.transition_score.detach().float().cpu()
        outputs = []

        for batch_index, length_value in enumerate(lengths):
            length = int(length_value)
            sentence_scores = scores[batch_index, :length].detach().float().cpu()
            sentence_labels = labels[batch_index, :length].detach().cpu()
            sentence_mask = candidates[batch_index, :length].detach().cpu()
            state_count = self.num_classes + 1
            dp = [[float('-inf')] * state_count for _ in range(length + 1)]
            back = [[None] * state_count for _ in range(length + 1)]
            dp[0][self.start_index] = 0.0

            for end in range(1, length + 1):
                for state in range(state_count):
                    dp[end][state] = dp[end - 1][state]
                    back[end][state] = ('skip', state)
                for width in range(1, min(sentence_scores.size(1), end) + 1):
                    start = end - width
                    if not bool(sentence_mask[start, width - 1]):
                        continue
                    label = int(sentence_labels[start, width - 1])
                    best_previous = max(range(state_count),
                                        key=lambda previous: dp[start][previous] +
                                        float(transition[previous, label]))
                    value = (dp[start][best_previous] + float(transition[best_previous, label]) +
                             float(sentence_scores[start, width - 1]))
                    if value > dp[end][label]:
                        dp[end][label] = value
                        back[end][label] = ('span', start, best_previous)

            final_state = max(range(state_count),
                              key=lambda state: dp[length][state] +
                              float(transition[state, self.end_index]))
            spans = []
            position, state = length, final_state
            while position > 0:
                action = back[position][state]
                if action is None or action[0] == 'skip':
                    position -= 1
                    continue
                start, previous = action[1], action[2]
                spans.append((start, position - 1, state))
                position, state = start, previous
            outputs.append(list(reversed(spans)))
        return outputs


class BertSemiMarkovNer(nn.Module):
    """BERT span encoder with batched or reference filtered semi-Markov head."""

    def __init__(self, bert, num_types, max_span_length, official_impl_path=None,
                 dropout=0.1, sample_rate=0.5, transition=True, backend='batched',
                 loss_reduction='sum'):
        super(BertSemiMarkovNer, self).__init__()
        if backend not in ('batched', 'official'):
            raise ValueError('backend must be batched or official')
        self.bert = bert
        self.num_types = int(num_types)
        self.max_span_length = int(max_span_length)
        self.backend = backend
        hidden = bert.config.hidden_size
        self.length_embedding = nn.Embedding(self.max_span_length + 1, min(64, hidden))
        self.span_projection = nn.Sequential(
            nn.Linear(hidden * 3 + self.length_embedding.embedding_dim, hidden),
            nn.GELU(), nn.Dropout(dropout))
        if backend == 'official':
            SpanGlobal = load_official_span_global(official_impl_path)
            self.span_global = SpanGlobal(hidden_size=hidden, num_classes=self.num_types + 1,
                                          sample_rate=sample_rate, model_type='fsemicrf',
                                          transition=transition)
        else:
            self.span_global = BatchedFilteredSemiMarkovCRF(
                hidden_size=hidden, num_classes=self.num_types + 1,
                sample_rate=sample_rate, transition=transition,
                loss_reduction=loss_reduction)

    def _span_batch(self, sequence, lengths, entities):
        batch = sequence.size(0)
        max_length = max(int(value) for value in lengths)
        device = sequence.device
        characters = sequence[:, 1:max_length + 1]
        prefix = torch.cat((characters.new_zeros(batch, 1, characters.size(-1)),
                            characters.cumsum(1)), dim=1)
        starts = torch.arange(max_length, device=device)
        length_tensor = torch.tensor(lengths, device=device, dtype=torch.long)
        representations = []
        masks = []

        width_limit = min(self.max_span_length, max_length)
        for width in range(1, width_limit + 1):
            ends = (starts + width - 1).clamp(max=max_length - 1)
            start_state = characters[:, starts]
            end_state = characters[:, ends]
            pooled = (prefix[:, ends + 1] - prefix[:, starts]) / float(width)
            length_ids = starts.new_full((batch, max_length), width)
            length_embedding = self.length_embedding(length_ids)
            projected = self.span_projection(torch.cat((start_state, end_state, pooled,
                                                         length_embedding), dim=-1))
            valid = (starts.view(1, -1) + width).le(length_tensor.view(-1, 1))
            representations.append(projected * valid.unsqueeze(-1).to(projected.dtype))
            masks.append(valid)

        span_rep = torch.stack(representations, dim=2)
        valid_mask = torch.stack(masks, dim=2).bool()
        labels = torch.zeros(batch, max_length, width_limit,
                             device=device, dtype=torch.long)
        for batch_index, gold_entities in enumerate(entities):
            previous_end = -1
            for start, end, label in sorted(gold_entities, key=lambda item: (item[0], item[1])):
                width = int(end) - int(start) + 1
                if int(start) <= previous_end:
                    raise ValueError('Semi-Markov baseline requires flat, non-overlapping gold spans')
                if 0 <= int(start) < max_length and 1 <= width <= width_limit:
                    labels[batch_index, int(start), width - 1] = int(label)
                previous_end = int(end)
        return span_rep, labels, valid_mask, length_tensor

    @staticmethod
    def _official_indices(batch, max_length, max_width, device):
        starts = torch.arange(max_length, device=device).view(max_length, 1).expand(max_length, max_width)
        widths = torch.arange(max_width, device=device).view(1, max_width)
        ends = starts + widths
        indices = torch.stack((starts, ends), dim=-1).view(1, -1, 2)
        return indices.expand(batch, -1, -1)

    def _encoded_batch(self, input_ids, attention_mask, lengths, entities):
        sequence = self.bert(input_ids=input_ids, attention_mask=attention_mask)[0]
        return self._span_batch(sequence, lengths, entities)

    def loss(self, input_ids, attention_mask, lengths, entities, return_components=False):
        span_rep, labels, valid_mask, length_tensor = self._encoded_batch(
            input_ids, attention_mask, lengths, entities)
        if self.backend == 'official':
            indices = self._official_indices(span_rep.size(0), span_rep.size(1),
                                             span_rep.size(2), span_rep.device)
            official_labels = labels.masked_fill(~valid_mask, -1)
            value = self.span_global.loss(span_rep=span_rep,
                                          span_label=official_labels.view(labels.size(0), -1),
                                          span_idx=indices)
            return (value, {'official_loss': value}) if return_components else value
        return self.span_global.loss(span_rep, labels, valid_mask, length_tensor,
                                     return_components=return_components)

    @torch.no_grad()
    def decode(self, input_ids, attention_mask, lengths):
        empty_entities = [[] for _ in lengths]
        span_rep, _, valid_mask, length_tensor = self._encoded_batch(
            input_ids, attention_mask, lengths, empty_entities)
        if self.backend == 'official':
            indices = self._official_indices(span_rep.size(0), span_rep.size(1),
                                             span_rep.size(2), span_rep.device)
            id_to_classes = {index: index for index in range(self.num_types + 1)}
            return self.span_global.predict_batch(
                span_rep=span_rep, span_idx=indices,
                mask=valid_mask.view(valid_mask.size(0), -1),
                id_to_classes=id_to_classes, decoding='fsemicrf')
        return self.span_global.decode(span_rep, valid_mask, length_tensor)
