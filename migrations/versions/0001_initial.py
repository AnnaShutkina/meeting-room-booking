"""Initial schema and PostgreSQL exclusion constraint."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
revision="0001_initial"
down_revision=None
branch_labels=None
depends_on=None
def upgrade():
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")
    op.create_table("users",sa.Column("id",sa.Integer,primary_key=True),sa.Column("username",sa.String(80),nullable=False,unique=True),sa.Column("password_hash",sa.String(255),nullable=False),sa.Column("role",sa.String(20),nullable=False))
    op.create_table("resources",sa.Column("id",sa.Integer,primary_key=True),sa.Column("name",sa.String(120),nullable=False,unique=True),sa.Column("capacity",sa.Integer,nullable=False),sa.Column("is_active",sa.Boolean,nullable=False),sa.Column("equipment",sa.Text,nullable=False),sa.Column("created_at",sa.DateTime(timezone=True),server_default=sa.func.now()))
    op.create_table("bookings",sa.Column("id",sa.Integer,primary_key=True),sa.Column("resource_id",sa.Integer,sa.ForeignKey("resources.id"),nullable=False),sa.Column("user_id",sa.Integer,sa.ForeignKey("users.id"),nullable=False),sa.Column("starts_at",sa.DateTime(timezone=True),nullable=False),sa.Column("ends_at",sa.DateTime(timezone=True),nullable=False),sa.Column("status",sa.String(20),nullable=False),sa.Column("comment",sa.Text),sa.Column("created_at",sa.DateTime(timezone=True),server_default=sa.func.now()),sa.Column("calendar_data_stale",sa.Boolean,nullable=False))
    op.create_index("ix_bookings_resource_start","bookings",["resource_id","starts_at"])
    op.create_index("ix_bookings_user_status","bookings",["user_id","status"])
    op.execute("""ALTER TABLE bookings ADD CONSTRAINT bookings_no_overlap EXCLUDE USING gist (resource_id WITH =, tstzrange(starts_at, ends_at, '[)') WITH &&) WHERE (status IN ('pending','confirmed'))""")
    op.create_table("idempotency_keys",sa.Column("id",sa.Integer,primary_key=True),sa.Column("key",sa.String(255),nullable=False,unique=True),sa.Column("body_hash",sa.String(64),nullable=False),sa.Column("booking_id",sa.Integer,sa.ForeignKey("bookings.id")))
def downgrade():
    op.drop_table("idempotency_keys"); op.drop_table("bookings"); op.drop_table("resources"); op.drop_table("users")
