# Prebuilt index startup

Clean checkout 833adf4 with new volumes and a cached Docker builder: ready=True, artifact restored=True, 142.32s from docker compose up to readiness. Target under 120s: NOT MET.

The 1,267-point archive contains dense and sparse vectors. Publication scan found zero credential, evaluation-field, or evaluation-text matches.

SHA-256 `8c54f093f4ca5b23f7ff504b52b11193e26c64790c9fe631892dbf21ca27a719`. The clock includes startup and any cached-image build work. It excludes cloning and the first public embedding download.

## Retest with the shared dependency layer

Fresh checkout 438afa3 with new volumes and a cached Docker builder: ready=True, artifact restored=True, 63.27s from docker compose up to readiness. Target under 120s: PASS.

The ingestion image reuses the API dependency layer. The first download of Docker dependencies and public embedding assets was cached for this retest.
