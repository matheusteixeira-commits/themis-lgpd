"""Uma ocorrência visível de propósito não isenta da verificação as outras cópias do valor."""

from themis_lgpd.formatos.verificacao import verificar_ausencia


def test_ocorrencia_visivel_sozinha_na_linha_nao_isenta_as_demais_copias():
    saida = "Tabela\nHipertensão\nPaciente identificada: [NOME]\nmarcador hipertensao_da_paciente"
    visivel = "Tabela\nHipertensão\nPaciente identificada: [NOME]"
    assert verificar_ausencia(saida, {"Hipertensão": "SAUDE"}, visivel=visivel)
