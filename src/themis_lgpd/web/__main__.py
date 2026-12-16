"""``python -m themis_lgpd.web``: a interface em http://127.0.0.1:8501, sem abrir o navegador (equivale a
``themis interface --sem-navegador``)."""

from . import servir

servir()
