"""Rebuild the executed research reader from public Markdown, tables and figures.

Install requirements-dev.txt. The reader displays saved aggregate results; it
never fits research models or reads proprietary market extracts. Its execution
kernel uses the same Python interpreter that runs this script.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import tempfile

TABLE = r'(?P<header>^### Table [^\n]+)\n\s*\n(?:\|[^\n]*\n)+\s*\n(?P<link>\[Complete table:[^\]]+\]\(\.\./results/tables/(?P<table>[^)]+)\))'
FIGURE = r'^!\[(?P<caption>[^\]]*)\]\(\.\./figures/(?P<figure>[^)]+)\)[ \t]*$'
ASSET = re.compile('(?:'+TABLE+')|(?:'+FIGURE+')', re.MULTILINE)
SETUP = '''from pathlib import Path
import csv
from html import escape
from IPython.display import HTML, Image, display

ROOT = Path.cwd().resolve()
if not (ROOT / "results" / "tables").is_dir():
    ROOT = ROOT.parent
if not (ROOT / "results" / "tables").is_dir():
    raise FileNotFoundError("Open the notebook from the repository root or its notebooks folder.")

def show_saved_table(filename, preview_rows=12):
    path = ROOT / "results" / "tables" / filename
    with path.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.reader(stream))
    heading, body = rows[0], rows[1:]
    out = '<div style="overflow-x:auto"><table><thead><tr>'
    out += ''.join('<th>' + escape(x) + '</th>' for x in heading) + '</tr></thead><tbody>'
    for row in body[:preview_rows]:
        out += '<tr>' + ''.join('<td style="padding:5px;white-space:nowrap">' + escape(x) + '</td>' for x in row) + '</tr>'
    out += '</tbody></table></div>'
    display(HTML(out))
    print(f"Saved aggregate table: {len(body)} rows. Complete data: results/tables/{filename}")

print("Reading published aggregate results and figures; no raw-data computation is performed.")
'''


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def build(root, output, *, execute=True, timeout=120):
    import nbformat
    root = Path(root).resolve()
    source = root / 'reports/full_analysis.md'
    source_bytes = source.read_bytes()
    source_digest = hashlib.sha256(source_bytes).hexdigest()
    markdown = source_bytes.decode('utf-8')
    intro_end = markdown.find('<a id="section-1"></a>')
    if intro_end <= 0:
        raise ValueError('The report must contain the section-1 anchor after its introduction')
    cells = [nbformat.v4.new_markdown_cell(markdown[:intro_end].strip()),
             nbformat.v4.new_code_cell(SETUP)]
    tables, figures, start = [], [], intro_end

    def add_markdown(text):
        if text.strip():
            cells.append(nbformat.v4.new_markdown_cell(text.strip()))

    for match in ASSET.finditer(markdown):
        add_markdown(markdown[start:match.start()])
        if match.group('table'):
            filename = match.group('table')
            if Path(filename).name != filename:
                raise ValueError('Table links must refer directly to results/tables files')
            path = root/'results/tables'/filename
            if not path.is_file():
                raise FileNotFoundError(path)
            tables.append(filename)
            add_markdown(match.group('header')+'\n\n'+match.group('link'))
            cells.append(nbformat.v4.new_code_cell(f'show_saved_table({filename!r})'))
        else:
            filename = match.group('figure')
            if Path(filename).name != filename:
                raise ValueError('Figure links must refer directly to figures files')
            path = root/'figures'/filename
            if not path.is_file():
                raise FileNotFoundError(path)
            figures.append(filename)
            if match.group('caption'):
                add_markdown(match.group('caption'))
            cells.append(nbformat.v4.new_code_cell(f'display(Image(filename=str(ROOT / "figures" / {filename!r})))'))
        start = match.end()
    add_markdown(markdown[start:])
    table_files = {p.name for p in (root/'results/tables').glob('*.csv')}
    figure_files = {p.name for p in (root/'figures').glob('*.png')}
    if len(tables)!=74 or len(set(tables))!=74 or set(tables)!=table_files:
        raise ValueError('The reader must reference all 74 published tables exactly once')
    if len(figures)!=14 or len(set(figures))!=14 or set(figures)!=figure_files:
        raise ValueError('The reader must reference all 14 published PNG figures exactly once')
    # Stable cell IDs make editorial rebuild diffs reviewable.
    for index, cell in enumerate(cells):
        cell['id'] = f'{index:03d}-'+hashlib.sha256(cell.source.encode()).hexdigest()[:12]
    notebook = nbformat.v4.new_notebook(cells=cells, metadata={
        'kernelspec':{'display_name':'Python 3','language':'python','name':'python3'},
        'language_info':{'name':'python'},
        'research_reader':{'source':'reports/full_analysis.md','source_sha256':source_digest,
                           'tables':74,'figures':14,'mode':'saved_aggregate_results'}})
    if execute:
        import sys
        from nbclient import NotebookClient
        from jupyter_client import KernelManager
        from jupyter_client.kernelspec import KernelSpecManager
        with tempfile.TemporaryDirectory(prefix='ndq-reader-kernel-') as scratch:
            kernel = Path(scratch)/'ndq-reader'
            kernel.mkdir()
            (kernel/'kernel.json').write_text(json.dumps({
                'argv':[sys.executable,'-m','ipykernel_launcher','-f','{connection_file}'],
                'display_name':'NDQ reader build','language':'python'}),encoding='utf-8')
            manager = KernelManager(kernel_name='ndq-reader',
                                    kernel_spec_manager=KernelSpecManager(kernel_dirs=[scratch]))
            NotebookClient(notebook, km=manager, timeout=timeout,
                           resources={'metadata':{'path':str(root)}}).execute(cleanup_kc=True)
        if any(o.output_type=='error' for c in notebook.cells for o in c.get('outputs',[])):
            raise RuntimeError('The reader contains an execution error')
        # Omit execution timing metadata while keeping real outputs/counts.
        for cell in notebook.cells:
            cell.metadata.pop('execution',None)
    nbformat.validate(notebook)
    output = Path(output).resolve()
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w',suffix='.ipynb',dir=output.parent,delete=False,encoding='utf-8') as stream:
        temporary = Path(stream.name)
        nbformat.write(notebook,stream)
    try:
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)
    return {'output':str(output),'sha256':sha(output),'source_sha256':source_digest,
            'tables':len(tables),'figures':len(figures),'code_cells':sum(c.cell_type=='code' for c in cells),
            'executed':execute}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[1],help='Repository root')
    parser.add_argument('--output',type=Path,help='Destination; defaults to notebooks/NDQ_Research.ipynb')
    parser.add_argument('--no-execute',action='store_true',help='Build source cells only; omit saved outputs')
    parser.add_argument('--timeout',type=int,default=120,help='Per-cell execution timeout in seconds')
    args=parser.parse_args()
    output=args.output or args.root/'notebooks/NDQ_Research.ipynb'
    print(json.dumps(build(args.root,output,execute=not args.no_execute,timeout=args.timeout),indent=2))


if __name__=='__main__':
    main()
