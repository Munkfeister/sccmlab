FROM registry.access.redhat.com/ubi9/ubi:latest

RUN dnf install -y \
    httpd \
    mod_auth_gssapi \
    krb5-workstation \
    && dnf clean all

RUN mkdir -p /run/httpd /var/log/httpd \
    && chown -R 1001:0 /run/httpd /var/log/httpd \
    && chmod -R g=u /run/httpd /var/log/httpd

USER 1001

EXPOSE 8080

CMD ["httpd", "-DFOREGROUND", "-f", "/etc/httpd/conf/httpd.conf", "-C", "Listen 8080"]
