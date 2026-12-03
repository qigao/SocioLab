"""Ephemeral OpenSSL-issued credentials for native tests and benchmarks.

No runtime credential generator, production material or mock TLS provider.
"""
from hashlib import sha256
from pathlib import Path
import ssl
import subprocess

def _openssl(*args):
    subprocess.run(["openssl",*map(str,args)],check=True,
        stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=20)


def _authority(root,name):
    cert,key=root/(name+".pem"),root/(name+".key")
    _openssl("req","-x509","-newkey","ec","-pkeyopt","ec_paramgen_curve:prime256v1",
        "-nodes","-days","2","-sha256","-subj","/CN="+name,
        "-addext","basicConstraints=critical,CA:TRUE",
        "-addext","keyUsage=critical,keyCertSign,cRLSign","-out",cert,"-keyout",key)
    key.chmod(0o600)
    return cert,key


def _certificate(root,name,authority,serial,*,server=False):
    cert,key,csr,ext=(root/(name+suffix) for suffix in (".pem",".key",".csr",".ext"))
    _openssl("req","-new","-newkey","ec","-pkeyopt","ec_paramgen_curve:prime256v1",
        "-nodes","-subj","/CN="+name,"-keyout",key,"-out",csr)
    key.chmod(0o600)
    ext.write_text("basicConstraints=critical,CA:FALSE\n"
        "keyUsage=critical,digitalSignature\nextendedKeyUsage="+
        ("serverAuth\nsubjectAltName=DNS:localhost,IP:127.0.0.1\n" if server else "clientAuth\n"))
    ca,ca_key=authority
    _openssl("x509","-req","-in",csr,"-CA",ca,"-CAkey",ca_key,
        "-set_serial",serial,"-days","2","-sha256","-extfile",ext,"-out",cert)
    return cert,key


def _trust_bundle(root,name,authority,*,revoked=()):
    directory=root/name
    directory.mkdir()
    ca,key=authority
    index=directory/"index.txt"
    index.write_text("")
    (directory/"serial").write_text("1000\n")
    (directory/"crlnumber").write_text("1000\n")
    config=directory/"ca.cnf"
    config.write_text("[ca]\ndefault_ca=issuer\n[issuer]\n"
        f"database={index}\nprivate_key={key}\ncertificate={ca}\n"
        f"new_certs_dir={directory}\nserial={directory/'serial'}\n"
        f"crlnumber={directory/'crlnumber'}\ndefault_md=sha256\ndefault_crl_days=2\n")
    for certificate in revoked:
        _openssl("ca","-config",config,"-revoke",certificate,"-batch")
    crl=directory/"issuer.crl"
    _openssl("ca","-config",config,"-gencrl","-out",crl,"-batch")
    bundle=directory/"trust.pem"
    bundle.write_bytes(ca.read_bytes()+crl.read_bytes())
    return bundle


def _fingerprint(cert):
    return sha256(ssl.PEM_cert_to_DER_cert(cert.read_text())).hexdigest()


def issue_client(root,name,authority,serial,trust):
    cert,key=_certificate(root,name,authority,serial)
    from sociolab.observation_service import TLS_CLIENT
    return {"schema":TLS_CLIENT,"certificate":str(cert),
        "private_key":str(key),"trust_bundle":str(trust),"server_hostname":"localhost"}


def benchmark_credentials(root):
    """Separate read, submit, health and shutdown principals under an ephemeral CA."""
    from sociolab.observation_service import TLS_SERVER
    ca=_authority(root,"benchmark-ca")
    cert,key=_certificate(root,"server",ca,2,server=True)
    trust=_trust_bundle(root,"trusted",ca)
    clients={}
    permissions={}
    for serial,(name,methods) in enumerate((
        ("reader",("head","changes","next","analysis")),
        ("publisher",("submit",)),("operator",("health",)),
        ("administrator",("shutdown",))),3):
        client=issue_client(root,name,ca,serial,trust)
        permissions[_fingerprint(Path(client["certificate"]))]=list(methods)
        for method in methods:
            clients[method]=client
    return {"schema":TLS_SERVER,"certificate":str(cert),"private_key":str(key),
        "trust_bundle":str(trust),"permissions":permissions},clients
