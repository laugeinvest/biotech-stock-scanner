from io import BytesIO
from zipfile import ZipFile
import pytest
from v36.edinet_documents import extract_edinet_xbrl_members

def archive(files):
    stream=BytesIO()
    with ZipFile(stream,"w") as z:
        for name,data in files.items():
            z.writestr(name,data)
    return stream.getvalue()

def test_extracts_only_xbrl_and_xml_members():
    payload=archive({"XBRL/PublicDoc/report.xbrl":b"<xbrl/>",
                     "XBRL/PublicDoc/context.xml":b"<xml/>",
                     "attachments/readme.txt":b"ignore"})
    result=extract_edinet_xbrl_members(payload)
    assert set(result)=={"XBRL/PublicDoc/report.xbrl","XBRL/PublicDoc/context.xml"}

def test_rejects_path_traversal_member():
    payload=archive({"../outside.xbrl":b"<xbrl/>"})
    with pytest.raises(ValueError):
        extract_edinet_xbrl_members(payload)

def test_rejects_expanded_archive_over_limit():
    payload=archive({"large.xbrl":b"x"*100})
    with pytest.raises(ValueError):
        extract_edinet_xbrl_members(payload,max_expanded_bytes=50)

def test_rejects_member_over_limit():
    payload=archive({"large.xbrl":b"x"*100})
    with pytest.raises(ValueError):
        extract_edinet_xbrl_members(payload,max_member_bytes=50)

def test_rejects_archive_without_xbrl_xml():
    payload=archive({"readme.txt":b"none"})
    with pytest.raises(ValueError):
        extract_edinet_xbrl_members(payload)
