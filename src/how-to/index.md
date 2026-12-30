# How-To Guides

Practical guides for common tasks.

These guides help you accomplish specific tasks with DataJoint. Unlike tutorials,
they assume you understand the basics and focus on getting things done.

## Setup

- [Installation](installation.md) — Installing DataJoint
- [Manage Secrets and Credentials](manage-secrets.md) — Secure configuration management
- [Configure Database Connection](configure-database.md) — Connection settings
- [Configure Object Storage](configure-storage.md) — S3, MinIO, file stores
- [Use the Command-Line Interface](use-cli.md) — Interactive REPL

## Schema Design

- [Define Tables](define-tables.md) — Table definition syntax
- [Model Relationships](model-relationships.ipynb) — Foreign key patterns
- [Master-Part Tables](master-part.ipynb) — Compositional data patterns
- [Design Primary Keys](design-primary-keys.md) — Key selection strategies
- [Read Schema Diagrams](read-diagrams.ipynb) — Interpret visual diagrams

## Project Management

- [Manage a Pipeline Project](manage-pipeline-project.md) — Multi-schema pipelines, team collaboration
- [Deploy to Production](deploy-production.md) — Production mode, a database per project, environment config

## Data Operations

- [Insert Data](insert-data.md) — Single rows, batches, transactions
- [Query Data](query-data.md) — Operators, restrictions, projections
- [Fetch Results](fetch-results.md) — DataFrames, dicts, streaming
- [Delete Data](delete-data.md) — Safe deletion with cascades

## Computation

- [Run Computations](run-computations.md) — populate() basics
- [Distributed Computing](distributed-computing.md) — Multi-process, cluster
- [Handle Errors](handle-errors.md) — Error recovery and job management
- [Monitor Progress](monitor-progress.md) — Dashboards and status

## Object Storage

- [Object Storage Overview](object-storage-overview.md) — Navigation guide for all storage docs
- [Choose a Storage Type](choose-storage-type.md) — Decision guide for codecs
- [Use Object Storage](use-object-storage.md) — When and how
- [Use the `<npy>` Codec](use-npy-codec.md) — NumPy arrays with lazy loading
- [Use Plugin Codecs](use-plugin-codecs.md) — Install codec packages via entry points
- [Create Custom Codecs](create-custom-codec.md) — Domain-specific types
- [Manage Large Data](manage-large-data.md) — Blobs, streaming, efficiency
- [Clean Up Object Storage](garbage-collection.md) — Garbage collection

## Maintenance

- [Migrate to v2.0](migrate-to-v20.md) — Upgrading existing pipelines
- [Alter Tables](alter-tables.md) — Schema evolution
- [Backup and Restore](backup-restore.md) — Data protection
- [Move a Project Off Schema-Name Prefixes](migrate-from-schema-prefixes.md) — A database or server per project

## Testing

- [Testing Best Practices](testing.md) — Integration testing with pytest
