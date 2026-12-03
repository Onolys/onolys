"""HLQC (High and Low Quality Counseling) archive to transcript.v1 and quality-only gold.v1.

Source: https://web.eecs.umich.edu/~mihalcea/downloads/HighLowQualityCounseling.zip
(Perez-Rosas et al., ACL 2019). The archive holds ``labels.csv`` (``id,label`` with
high/low) and ``transcripts/<id>`` text files: one turn per line, ``T:<TAB>text`` (therapist)
or ``C:<TAB>text`` (client), from automatic video captions. There are no behaviour codes, so
gold carries the session ``quality_label`` only (counts all null).

A few lines deviate (``T: <TAB>``, ``C<TAB>``, one file using ``T: text``) and are accepted.
A line with no speaker tag (a caption wrap) is appended to the previous turn and counted in
the report. Text before the first speaker tag is an error: speakers are never guessed.
"""
import re

from .base import Converter

_ROOT = "HighLowQualityCounseling/"
_LINE = re.compile(r"^([TC])(?:\s*:?\s*\t|\s*:\s*)(.*)$")


class HlqcConverter(Converter):
    """Prepare caption transcripts and session-level high or low labels from the counseling archive."""
    dataset_id = "hlqc"
    source_format = "hlqc_zip"

    def read(self, raw):
        """Return (labels by id, {session id: (id, transcript text)}); macOS junk is ignored."""
        members = self.read_zip(raw / "HighLowQualityCounseling.zip")
        rows = self.parse_csv(members[_ROOT + "labels.csv"].decode("utf-8-sig"))
        labels = {row["id"]: row["label"] for row in rows}
        transcripts = {name.rsplit("/", 1)[1].replace("_", "-"): (
            name.rsplit("/", 1)[1], self._decode(name, data))
            for name, data in members.items() if name.startswith(_ROOT + "transcripts/")}
        for ident, label in labels.items():
            if label not in ("high", "low") or not ident.startswith(label + "_"):
                raise ValueError(f"Label {label!r} does not match id {ident!r}")
        return labels, transcripts

    @staticmethod
    def _decode(name, data):
        """Interpret transcript bytes as UTF-8 and identify the failing archive member if decoding fails."""
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError as error:
            raise ValueError(f"Transcript {name.rsplit('/', 1)[1]} is not valid UTF-8") from error

    def quality(self, source, session):
        """Look up the rating by the original archive transcript ID before normalization."""
        return source[0][source[1][session.session_id][0]]

    def turns(self, source, session):
        """Convert speaker-tagged captions into utterances and append untagged lines to the prior utterance."""
        turns, appended = [], 0
        for line in source[1][session.session_id][1].lstrip("﻿").splitlines():
            if not line.strip():
                continue
            match = _LINE.match(line)
            if match is None:
                if not turns:
                    raise ValueError("Text before the first speaker tag")
                turns[-1]["text"] += " " + " ".join(line.split())
                appended += 1
                continue
            body = " ".join(match[2].split())
            if body:
                turns.append(self.make_turn(len(turns) + 1, match[1], body))
        if appended:
            self.note(f"{session.session_id}: {appended} unlabeled line(s) "
                      "appended to the previous turn")
        return turns
