"""
Workaround for oss-cad-suite's MinGW-built embedded Python on Windows: its
_ssl extension is missing the Windows-only enum_certificates/enum_crls
symbols that the standard library's ssl.py unconditionally imports on
win32, which otherwise makes `import ssl` -- and therefore pip, requests,
the openai SDK, anything needing HTTPS -- fail entirely with:

    ImportError: cannot import name 'enum_certificates' from '_ssl'

Those two functions are only used to read certificates out of the Windows
certificate store (ssl.enum_certificates_windows_store and friends); we
don't need that path -- HTTPS verification instead uses the bundled CA
file (SSL_CERT_FILE, already set by environment.ps1). Stubbing them out as
harmless no-ops lets the rest of the (fully functional) ssl/OpenSSL
machinery load and work normally.

Import this BEFORE anything that imports `ssl` (pip, requests, openai...):
    import _ssl_shim  # noqa: F401
"""
import _ssl

if not hasattr(_ssl, "enum_certificates"):
    _ssl.enum_certificates = lambda store_name: []
if not hasattr(_ssl, "enum_crls"):
    _ssl.enum_crls = lambda store_name: []
