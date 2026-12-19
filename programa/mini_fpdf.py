# -*- coding: utf-8 -*-
"""
mini_fpdf.py - Generador de PDF minimo SIN DEPENDENCIAS (solo libreria estandar).

Reemplaza a fpdf2 para generar_pdf_cierre.py.  Funciona con cualquier Python
(32 o 64 bits, 3.7+) sin instalar nada.  Implementa solo lo que usa el cierre:
  FPDF(orientation, unit, format), set_margins, set_auto_page_break, add_page,
  set_font (Helvetica B/I), set_text_color, set_draw_color, set_fill_color,
  set_line_width, set_xy, rect, line, cell, image (JPEG / PNG sin alfa), output.
"""
import unicodedata
import zlib

# ── Anchos AFM de Helvetica (ASCII 32..126) ───────────────────────────────────
_W_REG = (
    [278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278]
    + [556] * 10
    + [278, 278, 584, 584, 584, 556, 1015]
    + [667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833,
       722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611]
    + [278, 278, 278, 469, 556, 333]
    + [556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833,
       556, 556, 556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500]
    + [334, 260, 334, 584]
)
_W_BOLD = (
    [278, 333, 474, 556, 556, 889, 722, 238, 333, 333, 389, 584, 278, 333, 278, 278]
    + [556] * 10
    + [333, 333, 584, 584, 584, 611, 975]
    + [722, 722, 722, 722, 667, 611, 778, 722, 278, 556, 722, 611, 833,
       722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611]
    + [333, 278, 333, 584, 556, 333]
    + [556, 611, 556, 611, 556, 333, 611, 611, 278, 278, 556, 278, 889,
       611, 611, 611, 611, 389, 556, 333, 611, 556, 778, 556, 556, 500]
    + [389, 280, 389, 584]
)

_FONTS = {
    '':   'Helvetica',
    'B':  'Helvetica-Bold',
    'I':  'Helvetica-Oblique',
    'BI': 'Helvetica-BoldOblique',
}


def _char_width(ch, bold):
    tabla = _W_BOLD if bold else _W_REG
    o = ord(ch)
    if 32 <= o <= 126:
        return tabla[o - 32]
    base = unicodedata.normalize('NFD', ch)[:1]
    if base and 32 <= ord(base) <= 126:
        return tabla[ord(base) - 32]
    return 556


def _a_latin1(txt):
    """Convierte a bytes cp1252 (WinAnsi); lo que no exista se vuelve '?'."""
    if not isinstance(txt, str):
        txt = str(txt)
    return txt.encode('cp1252', 'replace')


def _escapar(b):
    return (b.replace(b'\\', b'\\\\').replace(b'(', b'\\(').replace(b')', b'\\)')
             .replace(b'\r', b'\\r'))


def _f(n):
    s = '%.3f' % n
    s = s.rstrip('0').rstrip('.')
    return s if s not in ('', '-0') else '0'


class FPDF(object):
    def __init__(self, orientation='P', unit='mm', format='Letter', **kw):
        self.k = {'mm': 72.0 / 25.4, 'pt': 1.0, 'cm': 72.0 / 2.54,
                  'in': 72.0}[unit]
        fmt = {'letter': (215.9, 279.4), 'a4': (210.0, 297.0)}
        w, h = fmt.get(str(format).lower(), (215.9, 279.4))
        if unit != 'mm':
            w, h = w * 72.0 / 25.4 / self.k, h * 72.0 / 25.4 / self.k
        if orientation.upper().startswith('L'):
            w, h = h, w
        self.w, self.h = w, h
        self.l_margin = self.t_margin = self.r_margin = 10.0
        self.c_margin = 1.0
        self.x = self.y = 10.0
        self.line_width = 0.2
        self.font_style = ''
        self.font_size_pt = 12.0
        self.draw_color = '0 G'
        self.fill_color = '0 g'
        self.text_color = '0 g'
        self._paginas = []      # lista de bytearray/str con el contenido
        self._buf = None
        self._imagenes = []     # dicts con los datos de cada imagen
        self._img_pag = []      # por pagina: lista de indices de imagen usados
        self._usadas = None
        self.auto_page_break = False
        self.page = 0

    # ── configuracion ─────────────────────────────────────────────────────────
    def set_margins(self, left, top, right=None):
        self.l_margin, self.t_margin = left, top
        self.r_margin = left if right is None else right

    def set_auto_page_break(self, auto=True, margin=0):
        self.auto_page_break = auto

    def set_title(self, *a, **k): pass
    def set_author(self, *a, **k): pass
    def set_creator(self, *a, **k): pass
    def set_compression(self, *a, **k): pass

    def add_page(self, *a, **k):
        self._buf = []
        self._usadas = []
        self._paginas.append(self._buf)
        self._img_pag.append(self._usadas)
        self.page += 1
        self.x, self.y = self.l_margin, self.t_margin
        # Reaplicar estado grafico en la pagina nueva
        self._emit('%s w' % _f(self.line_width * self.k))
        self._emit(self.draw_color)
        self._emit(self.fill_color)

    def set_font(self, family='Helvetica', style='', size=0):
        style = ''.join(sorted(set(style.upper().replace('U', ''))))
        style = {'': '', 'B': 'B', 'I': 'I', 'BI': 'BI', 'IB': 'BI'}.get(style, '')
        self.font_style = style
        if size:
            self.font_size_pt = float(size)

    def _rgb(self, r, g=None, b=None):
        if g is None:
            g = b = r
        return '%s %s %s' % (_f(r / 255.0), _f(g / 255.0), _f(b / 255.0))

    def set_text_color(self, r, g=None, b=None):
        self.text_color = self._rgb(r, g, b) + ' rg'

    def set_draw_color(self, r, g=None, b=None):
        self.draw_color = self._rgb(r, g, b) + ' RG'
        if self._buf is not None:
            self._emit(self.draw_color)

    def set_fill_color(self, r, g=None, b=None):
        self.fill_color = self._rgb(r, g, b) + ' rg'
        if self._buf is not None:
            self._emit(self.fill_color)

    def set_line_width(self, w):
        self.line_width = w
        if self._buf is not None:
            self._emit('%s w' % _f(w * self.k))

    def set_xy(self, x, y):
        self.x, self.y = x, y

    def set_x(self, x): self.x = x
    def set_y(self, y): self.y = y
    def get_x(self): return self.x
    def get_y(self): return self.y

    def ln(self, h=None):
        self.x = self.l_margin
        self.y += self.font_size_pt / self.k * 1.25 if h is None else h

    # ── dibujo ────────────────────────────────────────────────────────────────
    def _emit(self, s):
        self._buf.append(s)

    def rect(self, x, y, w, h, style=''):
        op = {'F': 'f', 'FD': 'B', 'DF': 'B'}.get(style.upper(), 'S')
        self._emit('%s %s %s %s re %s' % (
            _f(x * self.k), _f((self.h - y - h) * self.k),
            _f(w * self.k), _f(h * self.k), op))

    def line(self, x1, y1, x2, y2):
        self._emit('%s %s m %s %s l S' % (
            _f(x1 * self.k), _f((self.h - y1) * self.k),
            _f(x2 * self.k), _f((self.h - y2) * self.k)))

    def get_string_width(self, txt):
        bold = 'B' in self.font_style
        total = sum(_char_width(c, bold) for c in
                    _a_latin1(txt).decode('cp1252', 'replace'))
        return total * self.font_size_pt / 1000.0 / self.k

    def cell(self, w=0, h=0, txt='', border=0, ln=0, align='', fill=False, *a, **k):
        if w == 0:
            w = self.w - self.r_margin - self.x
        x, y = self.x, self.y
        if fill:
            self.rect(x, y, w, h, 'F')
        if border == 1 or border is True:
            self.rect(x, y, w, h)
        if txt != '' and txt is not None:
            b = _escapar(_a_latin1(txt))
            ancho = self.get_string_width(txt)
            a = (align or 'L').upper()
            if a == 'R':
                dx = w - self.c_margin - ancho
            elif a == 'C':
                dx = (w - ancho) / 2.0
            else:
                dx = self.c_margin
            fs = self.font_size_pt / self.k
            ty = self.h - (y + 0.5 * h + 0.3 * fs)
            fuente = 'F%d' % (2 if 'B' in self.font_style else 1)
            if 'I' in self.font_style:
                fuente = 'F%d' % (4 if 'B' in self.font_style else 3)
            self._emit('BT %s /%s %s Tf %s %s Td (%s) Tj ET' % (
                self.text_color, fuente, _f(self.font_size_pt),
                _f((x + dx) * self.k), _f(ty * self.k),
                b.decode('latin-1')))
        self.x = x + w

    # ── imagenes ──────────────────────────────────────────────────────────────
    def image(self, name, x=None, y=None, w=0, h=0, *a, **k):
        datos = self._leer_imagen(name)
        iw, ih = datos['w'], datos['h']
        if not w and not h:
            w = iw * 25.4 / 96.0
            h = ih * 25.4 / 96.0
        elif not w:
            w = h * iw / float(ih)
        elif not h:
            h = w * ih / float(iw)
        if x is None: x = self.x
        if y is None: y = self.y
        self._imagenes.append(datos)
        idx = len(self._imagenes) - 1
        self._usadas.append(idx)
        self._emit('q %s 0 0 %s %s %s cm /Im%d Do Q' % (
            _f(w * self.k), _f(h * self.k),
            _f(x * self.k), _f((self.h - y - h) * self.k), idx))

    @staticmethod
    def _leer_imagen(ruta):
        with open(ruta, 'rb') as fh:
            raw = fh.read()
        if raw[:2] == b'\xff\xd8':                      # JPEG
            i = 2
            while i < len(raw):
                if raw[i] != 0xFF:
                    i += 1
                    continue
                m = raw[i + 1]
                if m in (0xC0, 0xC1, 0xC2):
                    h = (raw[i + 5] << 8) | raw[i + 6]
                    w = (raw[i + 7] << 8) | raw[i + 8]
                    comp = raw[i + 9]
                    cs = {1: '/DeviceGray', 3: '/DeviceRGB', 4: '/DeviceCMYK'}[comp]
                    return {'w': w, 'h': h, 'cs': cs, 'bpc': 8,
                            'filter': '/DCTDecode', 'data': raw}
                i += 2 + ((raw[i + 2] << 8) | raw[i + 3])
            raise ValueError('JPEG invalido')
        if raw[:8] == b'\x89PNG\r\n\x1a\n':              # PNG
            import struct
            pos, idat, w = 8, b'', 0
            while pos < len(raw):
                ln, tipo = struct.unpack('>I4s', raw[pos:pos + 8])
                cuerpo = raw[pos + 8:pos + 8 + ln]
                if tipo == b'IHDR':
                    w, h, bpc, ct, _, _, ent = struct.unpack('>IIBBBBB', cuerpo)
                elif tipo == b'IDAT':
                    idat += cuerpo
                pos += 12 + ln
            if ct not in (0, 2) or bpc != 8 or ent:
                raise ValueError('PNG no soportado (use JPG o PNG sin transparencia)')
            return {'w': w, 'h': h, 'bpc': 8,
                    'cs': '/DeviceGray' if ct == 0 else '/DeviceRGB',
                    'filter': '/FlateDecode',
                    'parms': '/DecodeParms << /Predictor 15 /Colors %d '
                             '/BitsPerComponent 8 /Columns %d >>' % (1 if ct == 0 else 3, w),
                    'data': idat}
        raise ValueError('Formato de imagen no soportado')

    # ── salida ────────────────────────────────────────────────────────────────
    def output(self, ruta=None, *a, **k):
        objs = []                                   # bytes de cada objeto

        def nuevo(b):
            objs.append(b)
            return len(objs)

        # 1 catalogo, 2 paginas (se rellenan al final)
        objs.append(b''); objs.append(b'')
        fonts = {}
        for i, nom in enumerate(['Helvetica', 'Helvetica-Bold',
                                 'Helvetica-Oblique', 'Helvetica-BoldOblique'], 1):
            fonts['F%d' % i] = nuevo(
                ('<< /Type /Font /Subtype /Type1 /BaseFont /%s '
                 '/Encoding /WinAnsiEncoding >>' % nom).encode('latin-1'))
        img_obj = {}
        for i, d in enumerate(self._imagenes):
            cab = ('<< /Type /XObject /Subtype /Image /Width %d /Height %d '
                   '/ColorSpace %s /BitsPerComponent %d /Filter %s %s /Length %d >>\nstream\n'
                   % (d['w'], d['h'], d['cs'], d['bpc'], d['filter'],
                      d.get('parms', ''), len(d['data']))).encode('latin-1')
            img_obj[i] = nuevo(cab + d['data'] + b'\nendstream')
        paginas = []
        for n, buf in enumerate(self._paginas):
            contenido = zlib.compress('\n'.join(buf).encode('latin-1', 'replace'))
            c = nuevo(('<< /Filter /FlateDecode /Length %d >>\nstream\n'
                       % len(contenido)).encode('latin-1') + contenido + b'\nendstream')
            xo = ''.join('/Im%d %d 0 R ' % (j, img_obj[j]) for j in self._img_pag[n])
            res = ('<< /Font << %s >> /XObject << %s >> >>' % (
                ' '.join('/%s %d 0 R' % (k_, v) for k_, v in fonts.items()), xo))
            p = nuevo(('<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %s %s] '
                       '/Resources %s /Contents %d 0 R >>' % (
                           _f(self.w * self.k), _f(self.h * self.k), res, c)
                       ).encode('latin-1'))
            paginas.append(p)
        objs[0] = b'<< /Type /Catalog /Pages 2 0 R >>'
        objs[1] = ('<< /Type /Pages /Count %d /Kids [%s] >>' % (
            len(paginas), ' '.join('%d 0 R' % p for p in paginas))).encode('latin-1')

        out = bytearray(b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n')
        offs = []
        for i, o in enumerate(objs, 1):
            offs.append(len(out))
            out += ('%d 0 obj\n' % i).encode() + o + b'\nendobj\n'
        xref = len(out)
        out += ('xref\n0 %d\n0000000000 65535 f \n' % (len(objs) + 1)).encode()
        for o in offs:
            out += ('%010d 00000 n \n' % o).encode()
        out += ('trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n'
                % (len(objs) + 1, xref)).encode()
        if ruta:
            with open(ruta, 'wb') as fh:
                fh.write(out)
            return None
        return bytes(out)
