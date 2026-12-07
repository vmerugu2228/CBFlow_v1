"""SmartSoC branding — one source for the terminal banner, the web logo and
the splash shown before a GUI / dashboard opens.

Values: flow(brand,*) in flow_registry.tcl (company, product, copyright,
disclaimer, logo, logo_web, splash_seconds).

    python3 -m core.branding banner                 print the terminal banner (stderr)
    python3 -m core.branding splash --what "<name>" show the splash (blocks splash_seconds)

The banner and the splash show only for a person at a terminal (stderr is a
tty): a daemon started in the background by SmartGrid gets neither.
"""
import base64
import os
import shutil
import subprocess
import sys
import time

from core import registry

GREEN, DIM, BOLD, RST = '\033[38;5;71m', '\033[2m', '\033[1m', '\033[0m'


def value(key):
    return registry.require_flow_value(f'brand,{key}')


def _path(key):
    p = value(key)
    return p if os.path.isabs(p) else os.path.join(registry.root(), p)


def logo_data_uri(web=True):
    """the logo as a data: URI for HTML pages (no static route needed)"""
    with open(_path('logo_web' if web else 'logo'), 'rb') as fh:
        return 'data:image/png;base64,' + base64.b64encode(fh.read()).decode()


def logo_img(height=34, style=''):
    return (f'<img src="{logo_data_uri()}" alt="smartsoc — A Virtusa Company" '
            f'style="height:{height}px;width:auto;vertical-align:middle;{style}">')


def banner_text(color=True):
    g, d, b, r = (GREEN, DIM, BOLD, RST) if color else ('', '', '', '')
    version = os.environ.get('CBFLOW_VERSION') or ''
    art = [
        f'{g}      ▄▄█████▄▄{r}',
        f'{g}    ▄███▀   ▀██▀{r}     {b}smartsoc{r}™',
        f'{g}    ▀███▄▄▄▄{r}           {d}A Virtusa Company{r}',
        f'{g}       ▀▀▀████▄{r}',
        f'{g}    ▄██▄    ▄███▀{r}     {b}{value("product")}{r}{(" " + version) if version else ""}',
        f'{g}     ▀▀█████▀▀{r}       {d}{value("copyright")}{r}',
    ]
    return '\n' + '\n'.join('  ' + a for a in art) + '\n\n'


def banner(force=False):
    if force or sys.stderr.isatty():
        sys.stderr.write(banner_text(color=sys.stderr.isatty()))
        sys.stderr.flush()


def splash(what, force=False):
    """block flow(brand,splash_seconds) showing logo + copyright + disclaimer:
    a wish window when there is a display, else the same text in the terminal"""
    if not (force or sys.stderr.isatty()):
        return
    secs = int(float(value('splash_seconds')))
    wish = shutil.which('wish') or shutil.which('wish8.6')
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'splash.tcl')
    if wish and os.environ.get('DISPLAY'):
        r = subprocess.run([wish, script, _path('logo_web'), str(secs), value('product'), value('tagline'),
                            value('about_domains'), value('about_race'), value('about_smartgrid'),
                            value('smartgenie'), value('copyright'), value('contact'), value('disclaimer'), what],
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        if r.returncode == 0:
            return
        sys.stderr.write(f'(splash window unavailable: {r.stderr.decode()[:120].strip()})\n')
    # no display / no Tk: the same notice in the terminal
    sys.stderr.write(banner_text(color=sys.stderr.isatty()))
    import textwrap
    for key in ('tagline', 'about_domains', 'about_race', 'about_smartgrid', 'smartgenie', 'contact', 'disclaimer'):
        for ln in textwrap.wrap(value(key), 92):          # centred, no headings
            sys.stderr.write(ln.center(96) + '\n')
        sys.stderr.write('\n')
    for n in range(secs, 0, -1):
        sys.stderr.write(f'\r  Opening {what} in {n} s … ')
        sys.stderr.flush()
        time.sleep(1)
    sys.stderr.write('\r' + ' ' * 60 + '\r')


if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('action', choices=['banner', 'splash'])
    ap.add_argument('--what', default='CBflow')
    ap.add_argument('--force', action='store_true')
    a = ap.parse_args()
    if a.action == 'banner':
        banner(a.force)
    else:
        splash(a.what, a.force)
