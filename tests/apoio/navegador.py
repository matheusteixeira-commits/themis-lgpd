"""Apoio aos testes da interface web no navegador (Playwright)."""


def abrir_pagina(navegador, url: str, **contexto):
    """Página da interface que registra em ``problemas`` erros de console, violações de CSP, diálogos e
    pedidos para fora da máquina."""
    ctx = navegador.new_context(**{"accept_downloads": True, "viewport": {"width": 1400, "height": 1000}, **contexto})
    p = ctx.new_page()
    p.problemas = []
    p.on("console", lambda m: m.type == "error" and p.problemas.append(f"console: {m.text}"))
    p.on("pageerror", lambda e: p.problemas.append(f"erro: {e}"))
    p.on("dialog", lambda d: (p.problemas.append(f"diálogo: {d.message}"), d.dismiss()))
    p.on("request", lambda r: r.url.startswith(url) or r.url.startswith(("blob:", "data:"))
         or p.problemas.append(f"pedido externo: {r.url}"))
    p.add_init_script("document.addEventListener('securitypolicyviolation', e => "
                      "console.error('CSP ' + e.violatedDirective + ' ' + e.blockedURI))")
    p.goto(url)
    return p
