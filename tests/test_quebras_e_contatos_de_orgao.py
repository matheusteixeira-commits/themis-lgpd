"""Correções da bateria de testes de lançamento (etapa 4): valor partido por quebra de linha, algarismo
sobrescrito de nota de rodapé, nome invertido seguido só de conector e contato do órgão sujeito da frase.

Os exemplos são fictícios e não vêm da base de lançamento (``benchmark/lancamento``). Cada regra tem a
contraprova: o caso parecido que deve continuar como estava.
"""

import io
import random
import zipfile

import docx

from themis_lgpd.formatos import anonimizar_arquivo
from themis_lgpd.reconhecedores.institucional import _frase_antes_sem_quebras
from themis_lgpd.texto import normalizar
from themis_lgpd.validadores import gerar_cnh, gerar_cpf


def _cpf_sem_pontuacao(semente: int) -> str:
    return gerar_cpf(random.Random(semente), formatado=False)


def _tipos(r) -> dict[str, tuple[str, str]]:
    return {e.valor: (e.tipo, e.acao) for e in r.entidades}


# --------------------------------------------------------------------------- normalização
def test_numero_pontuado_partido_e_reunido_com_mapa():
    original = "inscrita no CPF sob o nº 418.207.\n339-05, compareceu"
    n = normalizar(original)
    assert "418.207.339-05" in n.texto
    i = n.texto.index("418.207.339-05")
    a, b = n.para_original(i, i + len("418.207.339-05"))
    assert n.original[a:b] == "418.207.\n339-05"


def test_numero_sem_pontuacao_so_e_reunido_com_digito_verificador_valido():
    cpf = _cpf_sem_pontuacao(7)
    assert cpf in normalizar(f"CPF {cpf[:5]}\n{cpf[5:]}, conforme").texto
    # Dez algarismos não formam documento com dígito verificador: as linhas ficam separadas.
    assert "12345\n67890" in normalizar("Total 12345\n67890 itens").texto


def test_item_de_lista_e_fim_de_frase_nao_sao_reunidos():
    assert "2018.\n2. Assim" in normalizar("na Lei nº 13.709/2018.\n2. Assim, decide-se").texto
    assert "2018.\n3456" in normalizar("em 2018.\n3456 pessoas foram atendidas").texto


def test_email_partido_junto_ao_arroba_ou_ao_ponto():
    assert "joana.prado@example.org" in normalizar("enviar para joana.prado@\nexample.org, como pedido").texto
    assert "joana.prado@example.org" in normalizar("enviar para joana.\nprado@example.org.").texto
    assert "fim do item.\nOutro" in normalizar("fim do item.\nOutro assunto").texto


def test_nome_continuado_na_linha_seguinte_vira_espaco():
    assert "Rafael de Albuquerque Monteiro" in normalizar("cartão de Rafael de Albuquerque\nMonteiro foi").texto
    assert "Rafael de Albuquerque Monteiro" in normalizar("cartão de Rafael de\nAlbuquerque Monteiro foi").texto
    assert "SOUSA TEIXEIRA" in normalizar("cartão de OTÁVIO SOUSA\nTEIXEIRA foi").texto
    # A linha seguinte não começa por nome, ou muda a grafia (cabeçalho em caixa alta e texto): a quebra fica.
    assert "Souza\nProcuradora" in normalizar("Helena Souza\nProcuradora do Estado").texto
    assert "GONÇALVES\nBento" in normalizar("PREFEITURA DE BENTO GONÇALVES\nBento Gonçalves ampliou").texto


def test_email_completo_no_fim_da_frase_nao_se_junta_a_linha_seguinte():
    assert "gov.br.\nRegistre-se" in normalizar("pelo e-mail ouvidoria@exemplo.gov.br.\nRegistre-se o pedido.").texto


def test_sobrescrito_antes_de_espaco_some_e_colado_vira_espaco():
    # Antes de espaço, o "¹" some: virar espaço deixaria dois espaços seguidos (no início da linha de
    # rodapé, o modelo de nomes perde o primeiro nome).
    n = normalizar("Lei nº 13.709/2018).¹ Segue")
    assert "2018). Segue" in n.texto
    i = n.texto.index("Segue")
    a, b = n.para_original(i, i + len("Segue"))
    assert n.original[a:b] == "Segue"
    # Colado ao texto seguinte, continua virando espaço, para não grudar o número da lei ao resto.
    assert "2018 , de" in normalizar("Lei nº 13.709/2018¹, de").texto


# --------------------------------------------------------------------------- análise
def test_cpf_e_cnh_partidos_sao_tarjados_por_inteiro(anon):
    cpf = _cpf_sem_pontuacao(11)
    cnh = gerar_cnh(random.Random(5))
    r = anon.anonimizar(f"O CPF de Otávio Brum é {cpf[:5]}\n{cpf[5:]}. A CNH dele é {cnh[:6]}\n{cnh[6:]}.")
    for parte in (cpf[:5], cpf[5:], cnh[:6], cnh[6:]):
        assert parte not in r.texto


def test_email_e_nome_partidos_sao_tarjados_por_inteiro(anon):
    r = anon.anonimizar("A resposta irá para joana.prado@\nexample.org, indicado por Rafael de Albuquerque\n"
                        "Monteiro, interessado.")
    for parte in ("joana.prado", "example.org", "Albuquerque", "Monteiro"):
        assert parte not in r.texto


def test_numero_de_lei_com_chamada_de_nota_fica_legivel(anon):
    r = anon.anonimizar("Pedido de acesso (cf. art. 7º da Lei nº 13.709/2018).¹ Segue a análise.²")
    assert "13.709/2018" in r.texto
    assert not r.entidades


def test_nome_invertido_seguido_so_de_conector_nao_interrompe_a_analise(anon):
    r = anon.anonimizar("RELAÇÃO DE ALUNOS\nCAVALCANTE TEIXEIRA, DE 9 ANOS, MATRICULADO NA ESCOLA CLASSE 07")
    assert "MATRICULADO" in r.texto


def test_iniciais_partidas_com_conector_no_inicio_da_linha_nao_interrompem_a_analise(anon):
    # "E." sozinho no início da linha é só conector para o teste de nome no fim do trecho.
    r = anon.anonimizar("A adolescente M.R.\nE., de 15 anos, foi ouvida na escola.")
    assert "foi ouvida" in r.texto
    assert "M.R." not in r.texto


# --------------------------------------------------------------------------- contato do órgão
_SEDE = ("A Ouvidoria-Geral do Distrito Federal, com sede em Setor Bancário Norte, Quadra 2, Bloco K, atende "
         "pelo telefone (61) 3343-4555 e pelo e-mail ouvidoria@exemplo.gov.br.")


def test_orgao_sujeito_da_frase_contato_e_sede_institucionais(anon):
    r = anon.anonimizar(_SEDE)
    tipos = _tipos(r)
    assert tipos["(61) 3343-4555"][0] == "CONTATO_INSTITUCIONAL"
    assert tipos["ouvidoria@exemplo.gov.br"][0] == "CONTATO_INSTITUCIONAL"
    assert any(t == "ENDERECO_INSTITUCIONAL" for t, _ in tipos.values())
    assert "(61) 3343-4555" in r.texto and "Quadra 2, Bloco K" in r.texto


def test_orgao_sujeito_em_frase_partida_em_linhas(anon):
    r = anon.anonimizar(_SEDE.replace("Bancário Norte", "Bancário\nNorte").replace("e pelo e-mail", "e\npelo e-mail"))
    assert "(61) 3343-4555" in r.texto and "ouvidoria@exemplo.gov.br" in r.texto


def test_administracao_regional_e_orgao(anon):
    r = anon.anonimizar("A Administração Regional de Ceilândia atende pelo telefone (61) 3371-2210.")
    assert _tipos(r)["(61) 3371-2210"][0] == "CONTATO_INSTITUCIONAL"


def test_contato_de_pessoa_continua_tarjado(anon):
    casos = [
        "A Secretaria informou que Helena Souza atende pelo telefone (61) 3343-4555.",
        "Helena Souza atende pelo telefone (61) 3343-4555.",
        "A Secretaria, por meio da servidora Helena Souza, atende pelo telefone (61) 3343-4555.",
    ]
    for texto in casos:
        r = anon.anonimizar(texto)
        assert "3343-4555" not in r.texto, texto


def test_endereco_de_pessoa_depois_da_sede_continua_tarjado(anon):
    r = anon.anonimizar("A Secretaria de Estado de Saúde, com sede no Setor de Autarquias Sul, notificou Helena "
                        "Souza na Quadra 5, Conjunto B, Casa 10.")
    assert "Conjunto B, Casa 10" not in r.texto


def test_email_com_nome_de_servidor_continua_tarjado(anon):
    r = anon.anonimizar("A Ouvidoria atende pelo e-mail helena.souza@exemplo.gov.br.")
    assert "helena.souza" not in r.texto


def test_frase_partida_em_linhas_para_na_pontuacao_do_fim_da_linha():
    # "br." não fecha frase no meio da linha ("gov.br. e"), mas fecha no fim dela.
    texto = "A Ouvidoria atende pelo e-mail ouvidoria@exemplo.gov.br.\nO requerente informou o telefone "
    assert _frase_antes_sem_quebras(texto, len(texto)).strip() == "O requerente informou o telefone"


def test_email_do_orgao_no_fim_da_frase_e_termo_generico_na_frase_seguinte(anon):
    r = anon.anonimizar("A Ouvidoria-Geral atende pelo e-mail ouvidoria@exemplo.gov.br.\n"
                        "O programa de prevenção ao HIV foi ampliado em 2025.")
    tipos = _tipos(r)
    assert tipos["ouvidoria@exemplo.gov.br"][0] == "CONTATO_INSTITUCIONAL"
    assert "HIV" in r.texto  # termo genérico, sem pessoa na frase: alerta, sem tarja


def test_segunda_expressao_de_sede_nao_estende_a_sede_do_orgao(anon):
    # Linhas de páginas diferentes unidas: "situado em" é do imóvel da pessoa, não do órgão.
    r = anon.anonimizar("A Polícia Civil, com sede em Setor Policial Sul, atende pelo telefone\n"
                        "O imóvel situado em Rua das Acácias, Casa 12, pertence a Helena Souza.")
    assert "Casa 12" not in r.texto


# --------------------------------------------------------------------------- arquivo
def test_docx_com_cpf_partido_por_quebra_de_linha(anon):
    cpf = _cpf_sem_pontuacao(23)
    d = docx.Document()
    run = d.add_paragraph().add_run(f"O CPF de Otávio Brum é {cpf[:5]}")
    run.add_break()
    run.add_text(f"{cpf[5:]}, conforme o cadastro.")
    buf = io.BytesIO()
    d.save(buf)
    r = anonimizar_arquivo(buf.getvalue(), "cpf.docx", anon)
    with zipfile.ZipFile(io.BytesIO(r.dados)) as z:
        xml = z.read("word/document.xml").decode("utf-8")
    assert cpf[:5] not in xml and cpf[5:] not in xml
