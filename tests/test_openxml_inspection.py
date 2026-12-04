"""Read-only OpenXML package inspection: stdlib API and CLI regressions."""
import io
import json
import sys
import unittest
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET

import xprobe
from scripts.xprobe_support import load_vendored

_cli_args = load_vendored("xprobe_cli_args", "vendor/cli_args.py")
Command = _cli_args.Command
run_command_bytes = _cli_args.run_command_bytes
run_cli = _cli_args.run_cli


_TYPES = b'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>'
_REL = 'http://schemas.openxmlformats.org/package/2006/relationships'


def package(extra=None):
    members = {
        "[Content_Types].xml": _TYPES,
        "_rels/.rels": (
            f'<Relationships xmlns="{_REL}">'
            '<Relationship Id="rId1" Type="officeDocument" Target="ppt/presentation.xml"/>'
            '</Relationships>'
        ).encode(),
        "ppt/presentation.xml": b'<presentation/>',
        "ppt/_rels/presentation.xml.rels": (
            f'<Relationships xmlns="{_REL}">'
            '<Relationship Id="rId1" Type="slide" Target="slides/slide1.xml"/>'
            '</Relationships>'
        ).encode(),
        "ppt/slides/slide1.xml": b'<slide><shape/></slide>',
    }
    members.update(extra or {})
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, value in members.items():
            archive.writestr(name, value)
    return buffer.getvalue()


class OpenXmlInspection(unittest.TestCase):
    def test_valid_pptx_file_and_memory(self):
        payload = package()
        result = xprobe.inspect_openxml(payload)
        self.assertEqual((result["kind"], result["members"], result["relationships"]),
                         ("pptx", 5, 2))
        self.assertEqual(result["issues"], [])
        self.assertEqual(next(p["elements"] for p in result["xml_parts"]
                              if p["path"] == "ppt/slides/slide1.xml"), 2)
        with TemporaryDirectory() as folder:
            path = Path(folder) / "a.pptx"
            path.write_bytes(payload)
            self.assertEqual(xprobe.inspect_openxml(path), result)
            proc = run_cli(Path(xprobe.__file__), "--openxml", str(path),
                           python_options=("-S",), timeout=15)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(json.loads(proc.stdout), result)

    def test_local_compression_method_mismatch(self):
        payload = bytearray(package())
        member = "ppt/slides/slide1.xml"
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            info = archive.getinfo(member)
            self.assertEqual(info.compress_type, zipfile.ZIP_DEFLATED)
            offset = info.header_offset + 8  # Local header compression method
        payload[offset:offset + 2] = zipfile.ZIP_STORED.to_bytes(2, "little")

        # The stdlib check was backported at different patch levels.
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            try:
                archive.read(member)
            except zipfile.BadZipFile:
                rejects_mismatch = True
            else:
                rejects_mismatch = False
        if rejects_mismatch:
            with self.assertRaisesRegex(ValueError, "^invalid ZIP package$") as caught:
                xprobe.inspect_openxml(bytes(payload))
            self.assertIsInstance(caught.exception.__cause__, zipfile.BadZipFile)
        else:
            self.assertEqual(xprobe.inspect_openxml(bytes(payload)), xprobe.inspect_openxml(package()))

    def test_xlsx_and_docx_discovery(self):
        for root, expected in (("xl/workbook.xml", "xlsx"),
                               ("word/document.xml", "docx")):
            result = xprobe.inspect_openxml(package({root: b"<root/>"}))
            self.assertEqual(result["kind"], "pptx")  # primary presentation takes precedence
            with zipfile.ZipFile(io.BytesIO(package())) as source:
                members = {n: source.read(n) for n in source.namelist()
                           if n not in ("ppt/presentation.xml", "ppt/_rels/presentation.xml.rels",
                                        "ppt/slides/slide1.xml", "_rels/.rels")}
            members[root] = b"<root/>"
            with io.BytesIO() as stream:
                with zipfile.ZipFile(stream, "w") as z:
                    for n, data in members.items():
                        z.writestr(n, data)
                self.assertEqual(xprobe.inspect_openxml(stream.getvalue())["kind"], expected)

    def test_missing_and_external_relationships(self):
        original = (
            f'<Relationships xmlns="{_REL}">'
            '<Relationship Id="a" Target="../media/missing.png"/>'
            '<Relationship Id="b" Target="https://example.org/asset.png" TargetMode="External"/>'
            '</Relationships>'
        ).encode()
        result = xprobe.inspect_openxml(package({"ppt/slides/_rels/slide1.xml.rels": original}))
        self.assertEqual(result["relationships"], 4)
        self.assertEqual(result["issues"], [{"kind": "missing_target",
                                            "part": "ppt/slides/_rels/slide1.xml.rels",
                                            "target": "ppt/media/missing.png"}])

    def test_invalid_relationships_and_xml(self):
        rels = (
            f'<Relationships xmlns="{_REL}">'
            '<Relationship Id="dup" Target="../oops.xml"/>'
            '<Relationship Id="dup" Target="../../../../outside.xml"/>'
            '</Relationships>'
        ).encode()
        result = xprobe.inspect_openxml(package({"ppt/slides/_rels/slide1.xml.rels": rels,
                                                "docProps/app.xml": b"<bad"}))
        kinds = {v["kind"] for v in result["issues"]}
        self.assertEqual(kinds, {"duplicate_or_empty_id", "missing_target",
                                 "invalid_target", "invalid_xml"})
        with TemporaryDirectory() as folder:
            path = Path(folder) / "bad.pptx"
            path.write_bytes(package({"docProps/app.xml": b"<bad"}))
            proc = run_cli(Path(xprobe.__file__), "--openxml", str(path),
                           python_options=("-S",), timeout=15)
            self.assertEqual(proc.returncode, 1)
            self.assertEqual(json.loads(proc.stdout)["issues"][0]["kind"], "invalid_xml")

    def test_invalid_root_namespaces_are_visible(self):
        result = xprobe.inspect_openxml(package({
            "[Content_Types].xml": b"<Types/>",
            "ppt/_rels/presentation.xml.rels": b"<Relationships/>",
        }))
        self.assertEqual({row["kind"] for row in result["issues"]},
                         {"invalid_content_types_root", "invalid_relationships_root"})

    def test_reject_unsafe_zips_and_limits(self):
        for bad in (b"not zip", package({"evil/../content.xml": b"<xml/>"}),
                    package({"docProps/x.xml": b"<!DOCTYPE x><x/>"}),
                    package({"too-big.xml": b"<x>" + b"a" * 100 + b"</x>"})):
            with self.subTest(bad=bad[:10]):
                with self.assertRaises(ValueError):
                    xprobe.inspect_openxml(bad, max_xml_bytes=40)
        with self.assertRaises(ValueError):
            xprobe.inspect_openxml(package(), max_members=2)
        with self.assertRaises(ValueError):
            xprobe.inspect_openxml(package(), max_total_bytes=10)
        with self.assertRaises(ValueError):
            xprobe.inspect_openxml(package(), max_members=0)
        with self.assertRaises(ValueError):
            xprobe.inspect_openxml(package({"docProps/x.xml": b"<!ENTITY x SYSTEM 'file:///etc/passwd'>"}))
        duplicate = io.BytesIO()
        with zipfile.ZipFile(duplicate, "w") as zipfile_out:
            zipfile_out.writestr("[Content_Types].xml", _TYPES)
            zipfile_out.writestr("ppt/presentation.xml", b"<presentation/>")
            zipfile_out.writestr("ppt/presentation.xml", b"<presentation/>")
        with self.assertRaises(ValueError):
            xprobe.inspect_openxml(duplicate.getvalue())


class XmlInventory(unittest.TestCase):
    def test_namespace_mixed_content_without_values(self):
        raw = ('<?before ok?><r xmlns="urn:r" xmlns:a="urn:a" a:secret="hidden">'
               '<a:item id="1"/>前&amp;後<a:item id="2"><![CDATA[中]]></a:item>'
               '<item xmlns="urn:other"/>終<!--note--></r>').encode("utf-8")
        report = xprobe.xml_inventory(raw)
        self.assertEqual(report["root"], "{urn:r}r")
        self.assertEqual(report["elements"], {"{urn:a}item": 2, "{urn:other}item": 1, "{urn:r}r": 1})
        self.assertEqual(report["attributes"], {"id": 2, "{urn:a}secret": 1})
        self.assertEqual(report["text_nodes"], 2)
        self.assertEqual(report["mixed_content_elements"], 1)
        self.assertEqual(report["cdata_nodes"], 1)
        self.assertEqual(report["comments"], 1)
        self.assertEqual(report["processing_instructions"], 1)
        self.assertEqual(report["namespaces"], [
            {"name": "xmlns", "uri": "urn:other"}, {"name": "xmlns", "uri": "urn:r"},
            {"name": "xmlns:a", "uri": "urn:a"}])
        for value in ("hidden", "note", "前", "中"):
            self.assertNotIn(value, json.dumps(report, ensure_ascii=False))
        with TemporaryDirectory() as folder:
            path = Path(folder) / "sample.xml"
            path.write_bytes(raw)
            cmd = [sys.executable, "-S", str(Path(xprobe.__file__)), "--xml-inventory"]
            for source, data in ((str(path), None), ("-", raw)):
                proc = run_command_bytes(Command((*cmd, source)), stdin=data, timeout=15)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertEqual(json.loads(proc.stdout), report)

    def test_xml_inventory_invalid_and_limits(self):
        for raw in (b'<x><y></x>', b'<p:x/>', b'<x a="1" a="2"/>',
                    b'<!DOCTYPE x [<!ENTITY e "x">]><x>&e;</x>',
                    b'<!DOCTYPE x SYSTEM "file:///etc/passwd"><x/>',
                    b'<x/>\x00', b'\xff'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                xprobe.xml_inventory(raw)
        for kwargs in ({"max_bytes": 2}, {"max_depth": 1}, {"max_nodes": 2}, {"max_nodes": True}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                xprobe.xml_inventory(b'<x><y/>text</x>', **kwargs)
        proc = run_command_bytes(
            Command((sys.executable, "-S", str(Path(xprobe.__file__)), "--xml-inventory", "-")),
            stdin=b'<bad>', timeout=15, allowed_codes=(2,),
        )
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, b"")


class OpenXmlRelationshipContract(unittest.TestCase):
    def test_resolve_internal_uris_for_all_office_formats(self):
        cases = [
            ("_rels/.rels", "ppt/presentation.xml", "ppt/presentation.xml"),
            ("ppt/_rels/presentation.xml.rels", "slides/slide1.xml", "ppt/slides/slide1.xml"),
            ("xl/_rels/workbook.xml.rels", "/xl/worksheets/sheet1.xml", "xl/worksheets/sheet1.xml"),
            ("word/_rels/document.xml.rels", "media/a%20b.png", "word/media/a b.png"),
            ("ppt/slides/_rels/slide1.xml.rels", "../media/picture.png", "ppt/media/picture.png"),
            ("_rels/document.xml.rels", "media/image.png#fragment", "media/image.png"),
        ]
        for part, target, expected in cases:
            with self.subTest(part=part, target=target):
                self.assertEqual(xprobe.openxml_relationship_target(part, target), expected)

    def test_reject_invalid_targets_and_relationship_parts(self):
        part = "ppt/_rels/presentation.xml.rels"
        for target in ("", "https://example.org/a", "//host/file", "../../x",
                       "/../../x", "%2e%2e/%2e%2e/x", "bad%ZZ", "bad%FF",
                       "a%00b", "a%5cb", "a\\b", "a?query", "a/", "a\nb"):
            with self.subTest(target=target), self.assertRaises(ValueError):
                xprobe.openxml_relationship_target(part, target)
        for path in ("ppt/../_rels/a.rels", "ppt/document.xml", "/_rels/.rels", "ppt/_rels/.rels"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                xprobe.openxml_relationship_target(path, "a.xml")

    def test_ordered_decoder_and_package_probe_share_findings(self):
        part = "ppt/_rels/presentation.xml.rels"
        raw = (f'<Relationships xmlns="{_REL}">'
               '<Relationship Id="a" Type="slide" Target="slides/slide1.xml"/>'
               '<Relationship Id="b" Type="slide" Target="/ppt/slides/slide1.xml"/>'
               '<Relationship Id="c" Type="hyperlink" TargetMode="External" Target="https://example.org/private"/>'
               '<Relationship Id="a" Type="slide" Target="../../outside.xml"/>'
               '</Relationships>').encode()
        report = xprobe.openxml_relationships(raw, part)
        rows = report["relationships"]
        self.assertEqual([row["id"] for row in rows], ["a", "b", "c", "a"])
        self.assertEqual([row["member"] for row in rows],
                         ["ppt/slides/slide1.xml", "ppt/slides/slide1.xml", None, None])
        self.assertNotIn("private", json.dumps(report))
        self.assertEqual(report["issues"], [
            {"kind": "duplicate_or_empty_id", "part": part},
            {"kind": "invalid_target", "part": part}])
        self.assertEqual(xprobe.inspect_openxml(package({part: raw}))["issues"], report["issues"])
        with self.assertRaises(ValueError):
            xprobe.openxml_relationships(b"<!DOCTYPE x><x/>", part)
