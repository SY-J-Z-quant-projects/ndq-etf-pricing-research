"""Build the three-page research-note PDF from public Markdown.

Install requirements-presentation.txt. Source links remain clickable and their
URLs are printed in a reference list. The generated PDF uses embedded fonts,
explicit metadata and Australia/Sydney timestamps. No market-data files are read.
"""
from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
import html
import json
from pathlib import Path
import re
import tempfile
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

FORMULAS = {
    r'V_t=\frac{S_0(F_t/F_0)+C_0}{D X_t}.': 'V(t) = [S0 x F(t) / F0 + C0] / [D x X(t)]',
    r'e_B=e_C-e_W/2,\qquad e_A=e_C+e_W/2.': 'Bid error = centre error - width error / 2; Ask error = centre error + width error / 2',
}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def build(source, output, *, expected_pages=3, author='SY-J-Z-quant-projects'):
    import reportlab
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
    from pypdf import PdfReader

    source, output = Path(source).resolve(), Path(output).resolve()
    source_bytes = source.read_bytes()
    source_digest = hashlib.sha256(source_bytes).hexdigest()
    note = source_bytes.decode('utf-8')
    fonts = Path(reportlab.__file__).parent/'fonts'
    for name,filename in [('Vera','Vera.ttf'),('Vera-Bold','VeraBd.ttf'),('Vera-Italic','VeraIt.ttf')]:
        pdfmetrics.registerFont(TTFont(name,str(fonts/filename)))
    pdfmetrics.registerFontFamily('Vera',normal='Vera',bold='Vera-Bold',italic='Vera-Italic',boldItalic='Vera-Bold')
    styles=getSampleStyleSheet()
    styles.add(ParagraphStyle('Body',fontName='Vera',fontSize=9.5,leading=14,spaceAfter=7,textColor=colors.HexColor('#25334a')))
    styles.add(ParagraphStyle('ReportTitle',fontName='Vera-Bold',fontSize=21,leading=27,spaceAfter=14,textColor=colors.HexColor('#102942')))
    styles.add(ParagraphStyle('Section',fontName='Vera-Bold',fontSize=12,leading=17,spaceBefore=12,spaceAfter=7,textColor=colors.HexColor('#116577'),keepWithNext=True))
    styles.add(ParagraphStyle('Cell',fontName='Vera',fontSize=8,leading=11,spaceAfter=0))
    styles.add(ParagraphStyle('Reference',fontName='Vera',fontSize=7.3,leading=10,spaceAfter=5,textColor=colors.HexColor('#40586a'),splitLongWords=True))
    references=[]

    def plain(text):
        substitutions={'—':'-','–':'-','−':'-','₀':'0','ₜ':'t','β':'beta','̂':'','≤':'<=','×':'x','₂':'2','₁':'1','₃':'3','‑':'-'}
        for original,replacement in substitutions.items():
            text=text.replace(original,replacement)
        escaped=html.escape(text)
        escaped=re.sub(r'\*\*(.+?)\*\*',r'<b>\1</b>',escaped)
        escaped=re.sub(r'`([^`]+)`',r'<font name="Vera">\1</font>',escaped)
        return escaped

    def inline(text):
        parts=[];position=0
        for match in re.finditer(r'\[([^\]]+)\]\(([^)]+)\)',text):
            parts.append(plain(text[position:match.start()]))
            label,url=match.groups()
            if urlsplit(url).scheme not in ('http','https'):
                raise ValueError('PDF source links must be absolute HTTP(S) URLs')
            if url not in [item[1] for item in references]:
                references.append((label,url))
            index=next(i+1 for i,item in enumerate(references) if item[1]==url)
            parts.append(f'<link href="{html.escape(url,quote=True)}" color="#116577"><u>{plain(label)}</u></link> [{index}]')
            position=match.end()
        parts.append(plain(text[position:]))
        return ''.join(parts)

    story=[];lines=note.splitlines();i=0
    while i<len(lines):
        line=lines[i].strip()
        if not line:
            i+=1;continue
        if line.startswith('# '):
            story.append(Paragraph(inline(line[2:]),styles['ReportTitle']));i+=1
        elif line.startswith('## '):
            story.append(Paragraph(inline(line[3:]),styles['Section']));i+=1
        elif line.startswith('|'):
            rows=[]
            while i<len(lines) and lines[i].strip().startswith('|'):
                values=[v.strip() for v in lines[i].strip().strip('|').split('|')]
                if not all(re.fullmatch(r'[:\- ]+',v) for v in values):
                    rows.append([Paragraph(inline(v),styles['Cell']) for v in values])
                i+=1
            if not rows or any(len(row)!=len(rows[0]) for row in rows):
                raise ValueError('Malformed Markdown table')
            columns=len(rows[0]);widths={2:[328,155],3:[135,180,168]}.get(columns,[483/columns]*columns)
            table=Table(rows,colWidths=widths,repeatRows=1,hAlign='LEFT')
            table.setStyle(TableStyle([
                ('BACKGROUND',(0,0),(-1,0),colors.HexColor('#e4eef4')),
                ('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),7),
                ('RIGHTPADDING',(0,0),(-1,-1),7),('TOPPADDING',(0,0),(-1,-1),6),
                ('BOTTOMPADDING',(0,0),(-1,-1),6),
                ('LINEBELOW',(0,0),(-1,0),0.5,colors.HexColor('#7997a8')),
                ('LINEBELOW',(0,1),(-1,-1),0.25,colors.HexColor('#dce2e7'))]))
            story.extend([table,Spacer(1,9)])
        elif line.startswith('$$'):
            if not line.endswith('$$') or line[2:-2] not in FORMULAS:
                raise ValueError('Add an explicit readable rendering for the changed equation')
            story.append(Paragraph(plain(FORMULAS[line[2:-2]]),styles['Body']));i+=1
        else:
            paragraph=[line];i+=1
            while i<len(lines) and lines[i].strip() and not lines[i].startswith(('#','|','$$')):
                paragraph.append(lines[i].strip());i+=1
            story.append(Paragraph(inline(' '.join(paragraph)),styles['Body']))
    if references:
        story.append(Spacer(1,3))
        for index,(label,url) in enumerate(references,1):
            target=html.escape(url,quote=True)
            story.append(Paragraph(f'[{index}] {plain(label)}: <link href="{target}" color="#116577">{html.escape(url)}</link>',styles['Reference']))

    now=datetime.now(ZoneInfo('Australia/Sydney'))
    offset=int(now.utcoffset().total_seconds()//60)
    stamp=now.strftime('D:%Y%m%d%H%M%S')+('+' if offset>=0 else '-')+f"{abs(offset)//60:02d}'{abs(offset)%60:02d}'"

    def page(canvas,doc):
        canvas.setTitle('NDQ ETF Valuation and Quote Diagnostics')
        canvas.setAuthor(author)
        canvas.setSubject('Valuation, cost-based quotes and market-price prediction')
        canvas.setCreator('NDQ research report builder')
        canvas.setKeywords('NDQ, ETF, valuation, futures, FX, market microstructure')
        canvas._doc.setDateFormatter(lambda *args:stamp)
        canvas.setFont('Vera',8);canvas.setFillColor(colors.HexColor('#607487'))
        canvas.drawString(56,30,'NDQ | Quantitative research')
        canvas.drawRightString(A4[0]-56,30,str(doc.page))

    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(suffix='.pdf',dir=output.parent,delete=False) as stream:
        temporary=Path(stream.name)
    try:
        SimpleDocTemplate(str(temporary),pagesize=A4,leftMargin=56,rightMargin=56,topMargin=43,bottomMargin=48).build(story,onFirstPage=page,onLaterPages=page)
        reader=PdfReader(temporary)
        if len(reader.pages)!=expected_pages:
            raise ValueError(f'Expected {expected_pages} pages, built {len(reader.pages)}; inspect the changed layout')
        links=[annotation.get_object().get('/A',{}).get('/URI') for p in reader.pages for annotation in p.get('/Annots',[])]
        if any(url not in links for _,url in references):
            raise ValueError('A source hyperlink was lost during PDF generation')
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)
    return {'output':str(output),'sha256':sha(output),'source_sha256':source_digest,
            'pages':len(reader.pages),'source_links':len(references),'created_sydney':now.isoformat()}


def main():
    root=Path(__file__).resolve().parents[1]
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',type=Path,default=root/'reports/research_note.md',help='Research-note Markdown source')
    parser.add_argument('--output',type=Path,default=root/'reports/NDQ_Research_Note.pdf',help='PDF destination')
    parser.add_argument('--expected-pages',type=int,default=3,help='Require this page count before replacing the destination')
    parser.add_argument('--author',default='SY-J-Z-quant-projects',help='PDF author metadata')
    args=parser.parse_args()
    print(json.dumps(build(args.source,args.output,expected_pages=args.expected_pages,author=args.author),indent=2))


if __name__=='__main__':
    main()
