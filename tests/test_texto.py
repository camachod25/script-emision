from app.domain.texto import recortar_bytes


def test_recorta_por_bytes_utf8_sin_romper_caracteres():
    texto = "á" * 3000                      # 6000 bytes en UTF-8
    r = recortar_bytes(texto, 4000)
    assert len(r.encode("utf-8")) <= 4000 and r == "á" * 2000


def test_texto_corto_queda_igual():
    assert recortar_bytes("hola", 4000) == "hola" and recortar_bytes(None, 10) is None
