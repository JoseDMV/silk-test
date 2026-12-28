class ErrorOperacion(ValueError):
    def __init__(self, mensaje: str, codigo: str, estado_http: int = 422):
        super().__init__(mensaje)
        self.codigo = codigo
        self.estado_http = estado_http
