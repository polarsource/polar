FROM rust:1.100-bookworm AS build
RUN sed -i -e 's|^mozilla/emSign_ECC_Root_CA_-_G3.crt|!&|' \
    -e 's|^mozilla/Comodo_AAA_Services_root.crt|!&|' /etc/ca-certificates.conf \
    && update-ca-certificates
WORKDIR /src
COPY Cargo.toml Cargo.lock ./
COPY crates/ crates/
COPY services/tasks-outbox/ services/tasks-outbox/
RUN cargo build --locked --release --package tasks-outbox

FROM buildpack-deps:bookworm-curl
RUN sed -i -e 's|^mozilla/emSign_ECC_Root_CA_-_G3.crt|!&|' \
    -e 's|^mozilla/Comodo_AAA_Services_root.crt|!&|' /etc/ca-certificates.conf \
    && update-ca-certificates
COPY --from=build /src/target/release/tasks-outbox /usr/local/bin/tasks-outbox
USER 65534:65534
ENTRYPOINT ["/usr/local/bin/tasks-outbox"]
