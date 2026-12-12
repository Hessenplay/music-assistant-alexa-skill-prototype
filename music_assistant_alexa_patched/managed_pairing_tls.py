"""Persistent local PKI for the dedicated managed-device listener.

No network trust bootstrap. Only the public CA is exported to the administrator.
Existing incomplete or corrupt identities are never silently replaced.
"""
import ipaddress
import os
from pathlib import Path
import ssl
import stat
import subprocess
import tempfile

def run(*args):
    return subprocess.run(["openssl", *map(str,args)], check=True,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)

def regular(path, secret=False):
    st = path.lstat()
    if not stat.S_ISREG(st.st_mode) or (secret and st.st_mode & 0o077):
        raise ValueError("Invalid TLS file type or permissions")
    return path

def verify_leaf(ca, cert, key, address):
    run("verify", "-x509_strict", "-purpose", "sslserver", "-verify_ip", address,
        "-CAfile", ca, cert)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(cert, key)

def issue_leaf(work, ca, ca_key, address, existing_key=None):
    cert, key, csr = work/"server.crt", work/"server.key", work/"server.csr"
    if existing_key is None:
        run("req","-new","-newkey","rsa:3072","-nodes","-subj","/CN=Managed Music Device",
            "-keyout",key,"-out",csr)
        key.chmod(0o600)
    else:
        key = existing_key
        run("req","-new","-key",key,"-subj","/CN=Managed Music Device","-out",csr)
    ext = work/"leaf.ext"
    ext.write_text("subjectAltName=IP:" + address + "\n"
                   "basicConstraints=critical,CA:FALSE\n"
                   "keyUsage=critical,digitalSignature,keyEncipherment\n"
                   "extendedKeyUsage=serverAuth\n"
                   "subjectKeyIdentifier=hash\n"
                   "authorityKeyIdentifier=keyid,issuer\n")
    run("x509","-req","-in",csr,"-CA",ca,"-CAkey",ca_key,
        "-set_serial","0x"+os.urandom(16).hex(),"-days","397","-sha256",
        "-extfile",ext,"-out",cert)
    verify_leaf(ca,cert,key,address)
    return cert,key

def ensure_tls(root, address):
    address = str(ipaddress.ip_address(address))
    root = Path(root)
    if not root.exists():
        root.mkdir(mode=0o700)
    st = root.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_mode & 0o077:
        raise ValueError("TLS directory must be private")
    ca, ca_key = root/"ca.crt", root/"ca.key"
    cert,key = root/"server.crt",root/"server.key"
    # If manually provisioned, respect the existing certificate and key.
    if not any(p.exists() or p.is_symlink() for p in (ca,ca_key)):
        if any(p.exists() or p.is_symlink() for p in (cert,key)):
            return regular(cert),regular(key,True)
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            work=Path(tmp)
            run("req","-x509","-newkey","rsa:3072","-nodes","-days","1825","-sha256",
                "-subj","/CN=Managed Music Local CA",
                "-addext","basicConstraints=critical,CA:TRUE,pathlen:0",
                "-addext","keyUsage=critical,keyCertSign,cRLSign",
                "-addext","subjectKeyIdentifier=hash",
                "-keyout",work/"ca.key","-out",work/"ca.crt")
            (work/"ca.key").chmod(0o600)
            new_cert,new_key=issue_leaf(work,work/"ca.crt",work/"ca.key",address)
            for name in ("ca.key","ca.crt","server.key","server.crt"):
                os.replace(work/name,root/name)
        return cert,key
    regular(ca)
    regular(ca_key,True)
    # CA identity is never replaced automatically. Refuse expiry approaching.
    run("x509","-in",ca,"-noout","-checkend",30*86400+397*86400)
    regular(cert)
    regular(key,True)
    # Existing credentials must match before any renewal. An address change
    # requires reissuing under the existing CA, not replacing the trust root.
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(cert,key)
    run("verify", "-x509_strict", "-no_check_time", "-purpose", "sslserver", "-CAfile", ca, cert)
    try:
        verify_leaf(ca,cert,key,address)
        run("x509","-in",cert,"-noout","-checkend",30*86400)
    except subprocess.CalledProcessError:
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            new_cert,_=issue_leaf(Path(tmp),ca,ca_key,address,existing_key=key)
            os.replace(new_cert,cert)
    return cert,key
