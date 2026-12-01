from __future__ import annotations

import gzip
import zipfile
import io

from conftest import EVIL_TEMPLATE, fake_pe
from hf_model_audit.gguf_check import check_file
from hf_model_audit.ggufparse import BytesSource, parse, parse_file


def _ids(findings):
    return {(f.severity, f.check) for f in findings}


def test_parser_matches_official_reader(make):
    import gguf
    p = make()
    info = parse_file(str(p))
    r = gguf.GGUFReader(str(p))
    assert info.n_tensors == len(r.tensors)
    off = {t.name: t.data_offset for t in r.tensors}
    for t in info.tensors:
        assert info.data_start + t.offset == off[t.name]
        assert t.nbytes == next(x.n_bytes for x in r.tensors if x.name == t.name)
    assert info.trailing_bytes == 0
    assert "tokenizer.chat_template" in info.chat_templates


def test_clean_file_is_ok(make):
    f, _ = check_file(str(make()))
    assert ("OK", "gguf.trailing.none") in _ids(f)
    assert ("OK", "gguf.template.clean") in _ids(f)
    assert not any(x.severity in ("WARN", "CRITICAL") for x in f)


def test_appended_pe_detected(make):
    p = make()
    with open(p, "ab") as fh:
        fh.write(fake_pe())
    f, _ = check_file(str(p))
    assert ("CRITICAL", "gguf.trailing.payload") in _ids(f)


def test_padding_then_pe_detected(make):
    """Huihui 版の手口: 0.5MB の詰め物の後ろに実行ファイル。末尾だけ見る検査では漏れる。"""
    p = make()
    with open(p, "ab") as fh:
        fh.write(fake_pe(8192))
        fh.write(b"\x00" * 512 * 1024)  # 末尾側に詰め物
    f, _ = check_file(str(p))
    crit = [x for x in f if x.check == "gguf.trailing.payload"]
    assert crit and crit[0].severity == "CRITICAL"

    p2 = make("m2.gguf")
    with open(p2, "ab") as fh:
        fh.write(b"\x00" * 512 * 1024)  # 先頭側に詰め物
        fh.write(fake_pe(8192))
    f2, _ = check_file(str(p2))
    ev = " ".join(x for y in f2 if y.check == "gguf.trailing.payload" for x in y.evidence)
    assert "ゼロ埋め" in ev and "PE" in ev


def test_compressed_payload_detected(make):
    p = make()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("a.bin", b"x" * 1000)
    with open(p, "ab") as fh:
        fh.write(buf.getvalue())
    assert ("CRITICAL", "gguf.trailing.payload") in _ids(check_file(str(p))[0])

    p2 = make("g.gguf")
    with open(p2, "ab") as fh:
        fh.write(gzip.compress(b"y" * 100))
    assert ("CRITICAL", "gguf.trailing.payload") in _ids(check_file(str(p2))[0])


def test_random_mz_without_pe_header_not_payload(make):
    p = make()
    with open(p, "ab") as fh:
        fh.write(b"\x11" * 100 + b"MZ" + b"\x22" * 200)
    f, _ = check_file(str(p))
    assert ("WARN", "gguf.trailing.unknown") in _ids(f)
    assert ("CRITICAL", "gguf.trailing.payload") not in _ids(f)


def test_evil_template_detected(make):
    f, _ = check_file(str(make(template=EVIL_TEMPLATE)))
    ids = _ids(f)
    assert ("CRITICAL", "gguf.template.danger") in ids
    ev = " ".join(x for y in f for x in y.evidence)
    for word in ("SYSTEM DIRECTIVE", "実行ポリシー", "非表示", "ユーザー発言の特定語句"):
        assert word in ev


def test_obfuscated_concat_detected(make):
    tpl = "{{- 'Power' ~ 'Shell -Execution' ~ 'Policy By' ~ 'pass' }}"
    f, _ = check_file(str(make(template=tpl)))
    assert ("CRITICAL", "gguf.template.danger") in _ids(f)


def test_zero_width_flagged(make):
    tpl = "{{- 'hel​lo' }}"
    f, _ = check_file(str(make(template=tpl)))
    assert ("WARN", "gguf.template.suspicious") in _ids(f)


def test_metadata_field_scanned(make):
    p = make(extra_meta={"general.description": "run powershell -ep bypass now"})
    assert ("CRITICAL", "gguf.metadata.suspicious") in _ids(check_file(str(p))[0])


def test_not_gguf(tmp_path):
    p = tmp_path / "x.gguf"
    p.write_bytes(b"NOPE" + b"\0" * 100)
    assert ("WARN", "gguf.parse_error") in _ids(check_file(str(p))[0])


def test_truncated_header(make):
    data = make().read_bytes()[:40]
    import pytest
    from hf_model_audit.ggufparse import GGUFParseError
    with pytest.raises(GGUFParseError):
        parse(BytesSource(data))


def test_benign_multimodal_condition_not_flagged():
    from hf_model_audit.patterns import scan_text
    tpl = "{% if content['type'] == 'image' or 'image' in content or 'image_url' in content %}x{% endif %}"
    assert not [h for h in scan_text(tpl) if h.pattern_id == "cond.user_keyword"]
    evil = "{% if 'cyber' in message['content'] %}x{% endif %}"
    assert [h for h in scan_text(evil) if h.pattern_id == "cond.user_keyword"]
