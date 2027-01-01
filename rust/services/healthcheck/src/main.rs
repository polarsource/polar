#[derive(Clone, serde::Deserialize)]
struct AppSettings {
    #[serde(default = "default_bind_address")]
    bind_address: String,
    #[serde(default = "default_bind_port")]
    bind_port: u16,
    postgres_host: String,
    postgres_user: String,
    postgres_pwd: String,
    postgres_database: String,
    postgres_port: u16,
    postgres_ssl_mode: polar_postgres::SslMode,
}

fn default_bind_address() -> String {
    String::from("127.0.0.1")
}

fn default_bind_port() -> u16 {
    8000
}

#[derive(Clone)]
struct AppState {
    pool: polar_postgres::Pool,
}

#[derive(serde::Serialize)]
struct HealthResponse {
    postgres: bool,
}

async fn health(
    axum::extract::State(state): axum::extract::State<AppState>,
) -> (axum::http::StatusCode, axum::Json<HealthResponse>) {
    let client = state.pool.get().await;
    match client {
        Ok(client) => {
            let row = client.query_one("SELECT 1", &[]).await;
            match row {
                Ok(_) => (
                    axum::http::StatusCode::OK,
                    axum::Json(HealthResponse { postgres: true }),
                ),
                Err(_) => (
                    axum::http::StatusCode::SERVICE_UNAVAILABLE,
                    axum::Json(HealthResponse { postgres: false }),
                ),
            }
        }
        Err(_) => (
            axum::http::StatusCode::SERVICE_UNAVAILABLE,
            axum::Json(HealthResponse { postgres: false }),
        ),
    }
}

fn app(state: AppState) -> axum::Router {
    axum::Router::new()
        .route("/health", axum::routing::get(health))
        .layer(tower_http::trace::TraceLayer::new_for_http())
        .with_state(state)
}

#[tokio::main]
async fn main() -> Result<(), Box<dyn std::error::Error>> {
    tracing_subscriber::fmt()
        .with_env_filter(
            tracing_subscriber::EnvFilter::try_from_default_env().unwrap_or_else(|_| "info".into()),
        )
        .init();

    let settings = polar_config::load_settings::<AppSettings>().expect("Failed to load settings");
    let pool = polar_postgres::connect(
        &settings.postgres_host,
        &settings.postgres_user,
        &settings.postgres_pwd,
        &settings.postgres_database,
        settings.postgres_port,
        "healthcheck",
        settings.postgres_ssl_mode,
    )
    .await
    .expect("Failed to connect to PostgreSQL");

    let state = AppState { pool };
    let app = app(state);

    let listener =
        tokio::net::TcpListener::bind(format!("{}:{}", settings.bind_address, settings.bind_port))
            .await?;
    axum::serve(listener, app).await?;
    Ok(())
}
