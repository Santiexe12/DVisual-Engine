class OptimizationError(Exception):
    def __init__(self, code, message, context=None, suggestion="Revisa el informe del trabajo y conserva la fuente."):
        super().__init__(message)
        self.code=code; self.message=message; self.context=context or {}; self.suggestion=suggestion
    def as_dict(self):
        return dict(code=self.code,message=self.message,context=self.context,suggestion=self.suggestion)

def require(test, code, message, **context):
    if not test: raise OptimizationError(code,message,context)
