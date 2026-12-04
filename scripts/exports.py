"""Readers for PDF and PPTX files (standard library only): PDF page count and metadata, PPTX parts and slide count. Used by
identity_scan.py (nothing identifying may sit inside a PDF or PPTX). PDF objects are often compressed (FlateDecode and object streams), so every stream is inflated and searched as well as the raw bytes."""
import re
import zipfile
import zlib

STREAM = re.compile(rb"stream\r?\n(.*?)\r?\nendstream", re.S)


def pdf_blobs(data):
    """The raw PDF bytes followed by every inflatable stream in it (object streams hold the page tree and the document information)."""
    yield "pdf bytes", data
    for i, m in enumerate(STREAM.finditer(data)):
        try:
            yield f"pdf stream {i}", zlib.decompress(m.group(1))
        except zlib.error:
            continue


def pdf_page_count(data):
    """Number of pages: the /Count of the page-tree root (a /Pages object with no /Parent), falling back to the number of /Type /Page objects."""
    blobs = [b for _, b in pdf_blobs(data)]
    pages = sum(len(re.findall(rb"/Type\s*/Page(?![s\w])", b)) for b in blobs)
    roots = []
    for b in blobs:
        for m in re.finditer(rb"<<[^<>]*?/Type\s*/Pages[^<>]*?>>", b):
            if b"/Parent" not in m.group(0):
                c = re.search(rb"/Count\s+(\d+)", m.group(0))
                if c:
                    roots.append(int(c.group(1)))
    return max(roots) if roots else pages


def pdf_metadata_text(data):
    """The document information strings (Author, Creator, Producer, Title, ...) and any XMP packet, as text blobs for scanning."""
    out = []
    for _, b in pdf_blobs(data):
        out += [m.group(0) for m in re.finditer(rb"/(?:Author|Creator|Producer|Title|Subject|Keywords|Company|LastModifiedBy)\s*(?:\([^)]*\)|<[0-9A-Fa-f]*>)", b)]
        out += [m.group(0) for m in re.finditer(rb"<x:xmpmeta.*?</x:xmpmeta>", b, re.S)]
    return out


def pptx_parts(path_or_file):
    """(part name, bytes) for every part of a PPTX (a zip): slides, notes, media, document properties, relationships."""
    with zipfile.ZipFile(path_or_file) as z:
        for n in z.namelist():
            yield n, z.read(n)


def pptx_slide_count(path_or_file):
    with zipfile.ZipFile(path_or_file) as z:
        return len([n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)])
