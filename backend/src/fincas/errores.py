"""Errores del dominio."""


class EntradaNoValida(ValueError):
    """La finca recibida no se puede aceptar.

    ``motivos`` guarda cada problema por separado; el mensaje (``str(error)``) los une en
    un texto pensado para el usuario final, sin jerga técnica.
    """

    def __init__(self, motivos: str | list[str]):
        self.motivos = [motivos] if isinstance(motivos, str) else list(motivos)
        super().__init__(unir_motivos(self.motivos))


def unir_motivos(motivos: list[str]) -> str:
    if len(motivos) == 1:
        return motivos[0]
    numerados = " ".join(f"{i}) {m}" for i, m in enumerate(motivos, start=1))
    return f"La finca tiene {len(motivos)} problemas: {numerados}"
