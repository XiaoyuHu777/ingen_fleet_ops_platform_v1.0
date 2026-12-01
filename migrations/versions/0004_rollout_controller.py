"""Create transactional staged rollouts and an append-only observation audit."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0004_rollout_controller"
down_revision = "0003_evaluation_gate"
branch_labels = None
depends_on = None


def upgrade() -> None:
    document = sa.JSON().with_variant(JSONB(), "postgresql")
    op.create_table(
        "rollouts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "target_digest",
            sa.String(64),
            sa.ForeignKey("artifacts.digest", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "baseline_digest",
            sa.String(64),
            sa.ForeignKey("artifacts.digest", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("selector", document, nullable=False),
        sa.Column("policy", document, nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("stage_index", sa.Integer(), nullable=False),
        sa.Column("health", document),
        sa.Column("baseline_health", document),
        sa.Column("reason", sa.String(1000)),
        sa.Column("idempotency_key", sa.String(128), unique=True),
        sa.Column("request_hash", sa.String(64)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deadline_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("paused_at", sa.DateTime(timezone=True)),
        sa.Column("breach_at", sa.DateTime(timezone=True)),
        sa.Column("rollback_completed_at", sa.DateTime(timezone=True)),
        sa.Column("rollback_outcome", sa.String(16)),
        sa.CheckConstraint(
            "status IN ('pending', 'running', 'paused', 'succeeded', "
            "'rolling_back', 'rolled_back', 'aborted')",
            name="ck_rollouts_status",
        ),
    )
    op.create_table(
        "rollout_stages",
        sa.Column(
            "rollout_id",
            sa.Uuid(),
            sa.ForeignKey("rollouts.id", ondelete="RESTRICT"),
            primary_key=True,
        ),
        sa.Column("index", sa.Integer(), primary_key=True),
        sa.Column("percent", sa.Integer(), nullable=False),
        sa.Column("target_count", sa.Integer(), nullable=False),
        sa.Column("bake_seconds", sa.Float(), nullable=False),
        sa.Column("bake_started_at", sa.DateTime(timezone=True)),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("result", sa.String(16)),
    )
    op.create_table(
        "rollout_members",
        sa.Column(
            "rollout_id",
            sa.Uuid(),
            sa.ForeignKey("rollouts.id", ondelete="RESTRICT"),
            primary_key=True,
        ),
        sa.Column(
            "robot_id",
            sa.Uuid(),
            sa.ForeignKey("robots.id", ondelete="RESTRICT"),
            primary_key=True,
        ),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("site", sa.String(200), nullable=False),
        sa.Column("platform", sa.String(128), nullable=False),
        sa.Column("assigned_stage", sa.Integer()),
        sa.Column("assigned_digest", sa.String(128)),
        sa.Column("assigned_at", sa.DateTime(timezone=True)),
        sa.Column("assigned_after_sequence", sa.BigInteger()),
        sa.Column("assigned_smoke_count", sa.BigInteger()),
        sa.Column("rollback_after_sequence", sa.BigInteger()),
        sa.Column("rollback_requested_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint(
            "rollout_id", "position", name="uq_rollout_member_position"
        ),
    )
    op.create_index("ix_rollout_members_robot_id", "rollout_members", ["robot_id"])
    op.create_table(
        "rollout_audit",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "rollout_id",
            sa.Uuid(),
            sa.ForeignKey("rollouts.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "robot_id", sa.Uuid(), sa.ForeignKey("robots.id", ondelete="RESTRICT")
        ),
        sa.Column("sequence", sa.BigInteger()),
        sa.Column("event", sa.String(32), nullable=False),
        sa.Column("stage_percent", sa.Integer()),
        sa.Column("details", document, nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "rollout_id", "robot_id", "sequence", name="uq_rollout_audit_robot_sequence"
        ),
    )
    op.create_index("ix_rollout_audit_rollout_id", "rollout_audit", ["rollout_id"])
    op.create_index(
        "ix_rollout_audit_rollout_robot_sequence",
        "rollout_audit",
        ["rollout_id", "robot_id", "sequence"],
    )
    if op.get_context().dialect.name == "postgresql":
        op.execute("""
            CREATE TRIGGER rollout_audit_append_only
            BEFORE UPDATE OR DELETE OR TRUNCATE ON rollout_audit
            FOR EACH STATEMENT EXECUTE FUNCTION reject_artifact_audit_change()
        """)
    else:
        for action in ("UPDATE", "DELETE"):
            op.execute(f"""
                CREATE TRIGGER rollout_audit_no_{action.lower()}
                BEFORE {action} ON rollout_audit
                BEGIN SELECT RAISE(ABORT, 'rollout audit is append-only'); END
            """)


def downgrade() -> None:
    op.drop_table("rollout_audit")
    op.drop_table("rollout_members")
    op.drop_table("rollout_stages")
    op.drop_table("rollouts")
