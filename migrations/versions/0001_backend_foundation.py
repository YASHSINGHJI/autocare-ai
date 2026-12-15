"""Create the private backend foundation schema."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.execute(sa.schema.CreateSchema('autocare'))

    op.create_table('command_receipt',
    sa.Column('principal_scope', sa.Text(), nullable=False),
    sa.Column('key', sa.Text(), nullable=False),
    sa.Column('request_hash', sa.String(length=64), nullable=False),
    sa.Column('response_status', sa.Integer(), nullable=False),
    sa.Column('response_body', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('principal_scope', 'key', name='receipt_scope_key'),
    schema='autocare'
    )
    op.create_table('contact_link',
    sa.Column('kipps_contact_id', sa.Text(), nullable=False),
    sa.Column('projection_generation', sa.BigInteger(), server_default='0', nullable=False),
    sa.Column('projected_generation', sa.BigInteger(), server_default='0', nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('kipps_contact_id'),
    schema='autocare'
    )
    op.create_table('slot',
    sa.Column('service_resource', sa.Text(), nullable=False),
    sa.Column('starts_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('ends_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.CheckConstraint("ends_at = starts_at + interval '30 minutes' AND mod(extract(epoch from starts_at), 1800) = 0", name='slot_fixed_interval'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('service_resource', 'starts_at', name='slot_resource_start'),
    schema='autocare'
    )
    op.create_index('slot_start', 'slot', ['starts_at'], unique=False, schema='autocare')
    op.create_table('vehicle',
    sa.Column('contact_id', sa.Uuid(), nullable=False),
    sa.Column('display_label', sa.Text(), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.ForeignKeyConstraint(['contact_id'], ['autocare.contact_link.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('id', 'contact_id', name='vehicle_owner'),
    schema='autocare'
    )
    op.create_index(op.f('ix_autocare_vehicle_contact_id'), 'vehicle', ['contact_id'], unique=False, schema='autocare')
    op.create_table('complaint',
    sa.Column('contact_id', sa.Uuid(), nullable=False),
    sa.Column('vehicle_id', sa.Uuid(), nullable=False),
    sa.Column('prior_complaint_id', sa.Uuid(), nullable=True),
    sa.Column('description', sa.Text(), nullable=False),
    sa.Column('language', sa.String(length=35), nullable=False),
    sa.Column('category', sa.Text(), nullable=True),
    sa.Column('safety_flag', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('state', sa.Text(), nullable=False),
    sa.Column('summary', sa.Text(), nullable=False),
    sa.Column('version', sa.BigInteger(), server_default='1', nullable=False),
    sa.Column('workflow_revision', sa.BigInteger(), server_default='0', nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.CheckConstraint("category IN ('mechanical','electrical','service_quality','other')", name='complaint_category'),
    sa.CheckConstraint("state IN ('RECEIVED','CLASSIFIED','BOOKED','IN_SERVICE','AWAITING_CONFIRMATION','REOPENED','ESCALATED','CLOSED','CANCELLED')", name='complaint_state'),
    sa.ForeignKeyConstraint(['contact_id'], ['autocare.contact_link.id'], ),
    sa.ForeignKeyConstraint(['prior_complaint_id', 'contact_id'], ['autocare.complaint.id', 'autocare.complaint.contact_id'], ),
    sa.ForeignKeyConstraint(['vehicle_id', 'contact_id'], ['autocare.vehicle.id', 'autocare.vehicle.contact_id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('id', 'contact_id', name='complaint_owner'),
    schema='autocare'
    )
    op.create_index('complaint_contact_state', 'complaint', ['contact_id', 'state'], unique=False, schema='autocare')
    op.create_index('complaint_vehicle_owner', 'complaint', ['vehicle_id', 'contact_id'], unique=False, schema='autocare')
    op.create_index(op.f('ix_autocare_complaint_prior_complaint_id'), 'complaint', ['prior_complaint_id'], unique=False, schema='autocare')
    op.create_index('one_active_case', 'complaint', ['contact_id'], unique=True, schema='autocare', postgresql_where=sa.text("state NOT IN ('CLOSED', 'CANCELLED')"))
    op.create_table('appointment',
    sa.Column('complaint_id', sa.Uuid(), nullable=False),
    sa.Column('slot_id', sa.Uuid(), nullable=False),
    sa.Column('status', sa.Text(), nullable=False),
    sa.Column('replaces_id', sa.Uuid(), nullable=True),
    sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.CheckConstraint("status IN ('BOOKED','IN_SERVICE','COMPLETED','SUPERSEDED','CANCELLED')", name='appointment_status'),
    sa.ForeignKeyConstraint(['complaint_id'], ['autocare.complaint.id'], ),
    sa.ForeignKeyConstraint(['replaces_id'], ['autocare.appointment.id'], ),
    sa.ForeignKeyConstraint(['slot_id'], ['autocare.slot.id'], ),
    sa.PrimaryKeyConstraint('id'),
    schema='autocare'
    )
    op.create_index(op.f('ix_autocare_appointment_complaint_id'), 'appointment', ['complaint_id'], unique=False, schema='autocare')
    op.create_index(op.f('ix_autocare_appointment_replaces_id'), 'appointment', ['replaces_id'], unique=False, schema='autocare')
    op.create_index(op.f('ix_autocare_appointment_slot_id'), 'appointment', ['slot_id'], unique=False, schema='autocare')
    op.create_index('one_active_appointment', 'appointment', ['complaint_id'], unique=True, schema='autocare', postgresql_where=sa.text("status IN ('BOOKED', 'IN_SERVICE')"))
    op.create_index('one_occupied_slot', 'appointment', ['slot_id'], unique=True, schema='autocare', postgresql_where=sa.text("status IN ('BOOKED', 'IN_SERVICE')"))
    op.create_table('case_event',
    sa.Column('complaint_id', sa.Uuid(), nullable=False),
    sa.Column('receipt_id', sa.Uuid(), nullable=False),
    sa.Column('version', sa.BigInteger(), nullable=False),
    sa.Column('from_state', sa.Text(), nullable=True),
    sa.Column('to_state', sa.Text(), nullable=False),
    sa.Column('event', sa.Text(), nullable=False),
    sa.Column('actor_ref', sa.Text(), nullable=False),
    sa.Column('reason', sa.Text(), nullable=True),
    sa.Column('at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.CheckConstraint("from_state IN ('RECEIVED','CLASSIFIED','BOOKED','IN_SERVICE','AWAITING_CONFIRMATION','REOPENED','ESCALATED','CLOSED','CANCELLED') AND to_state IN ('RECEIVED','CLASSIFIED','BOOKED','IN_SERVICE','AWAITING_CONFIRMATION','REOPENED','ESCALATED','CLOSED','CANCELLED') OR from_state IS NULL AND to_state IN ('RECEIVED','CLASSIFIED','BOOKED','IN_SERVICE','AWAITING_CONFIRMATION','REOPENED','ESCALATED','CLOSED','CANCELLED')", name='case_event_states'),
    sa.ForeignKeyConstraint(['complaint_id'], ['autocare.complaint.id'], ),
    sa.ForeignKeyConstraint(['receipt_id'], ['autocare.command_receipt.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('complaint_id', 'version', name='case_event_version'),
    schema='autocare'
    )
    op.create_index(op.f('ix_autocare_case_event_receipt_id'), 'case_event', ['receipt_id'], unique=False, schema='autocare')
    op.create_table('handoff',
    sa.Column('complaint_id', sa.Uuid(), nullable=False),
    sa.Column('prior_state', sa.Text(), nullable=False),
    sa.Column('reason', sa.Text(), nullable=False),
    sa.Column('context_summary', sa.Text(), nullable=False),
    sa.Column('status', sa.Text(), server_default='PENDING', nullable=False),
    sa.Column('advisor_ref', sa.Text(), nullable=True),
    sa.Column('acknowledged_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('disposition', sa.Text(), nullable=True),
    sa.Column('native_status', sa.Text(), server_default='UNVERIFIED', nullable=False),
    sa.Column('external_ref', sa.Text(), nullable=True),
    sa.Column('reconciled_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.CheckConstraint("native_status IN ('UNVERIFIED','ASSIGNED','HANDED_BACK')", name='native_status'),
    sa.CheckConstraint("prior_state IN ('RECEIVED','CLASSIFIED','BOOKED','IN_SERVICE','AWAITING_CONFIRMATION','REOPENED','ESCALATED','CLOSED','CANCELLED')", name='handoff_prior_state'),
    sa.CheckConstraint("status IN ('PENDING','ACKNOWLEDGED','RELEASED')", name='handoff_status'),
    sa.ForeignKeyConstraint(['complaint_id'], ['autocare.complaint.id'], ),
    sa.PrimaryKeyConstraint('id'),
    schema='autocare'
    )
    op.create_index('handoff_pending', 'handoff', ['status', 'created_at'], unique=False, schema='autocare', postgresql_where=sa.text("status = 'PENDING'"))
    op.create_index(op.f('ix_autocare_handoff_complaint_id'), 'handoff', ['complaint_id'], unique=False, schema='autocare')
    op.create_index('one_unreleased_handoff', 'handoff', ['complaint_id'], unique=True, schema='autocare', postgresql_where=sa.text("status <> 'RELEASED'"))
    op.create_table('outbox_job',
    sa.Column('complaint_id', sa.Uuid(), nullable=False),
    sa.Column('appointment_id', sa.Uuid(), nullable=True),
    sa.Column('kind', sa.Text(), nullable=False),
    sa.Column('workflow_revision', sa.BigInteger(), nullable=False),
    sa.Column('projection_generation', sa.BigInteger(), nullable=True),
    sa.Column('status', sa.Text(), server_default='READY', nullable=False),
    sa.Column('due_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('attempts', sa.Integer(), server_default='0', nullable=False),
    sa.Column('lease_token', sa.Uuid(), nullable=True),
    sa.Column('lease_owner', sa.Text(), nullable=True),
    sa.Column('lease_until', sa.DateTime(timezone=True), nullable=True),
    sa.Column('provider_ref', sa.Text(), nullable=True),
    sa.Column('last_error_code', sa.Text(), nullable=True),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.CheckConstraint("(kind IN ('REMIND','CONFIRM') AND appointment_id IS NOT NULL) OR (kind = 'CRM_SYNC' AND projection_generation IS NOT NULL)", name='job_scope'),
    sa.CheckConstraint("status IN ('READY','RETRY','CLAIMED','DISPATCHING','ACCEPTED','DELIVERED','FAILED','UNKNOWN','CANCELLED')", name='job_status'),
    sa.ForeignKeyConstraint(['appointment_id'], ['autocare.appointment.id'], ),
    sa.ForeignKeyConstraint(['complaint_id'], ['autocare.complaint.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('complaint_id', 'projection_generation', name='once_per_projection'),
    schema='autocare'
    )
    op.create_index(op.f('ix_autocare_outbox_job_appointment_id'), 'outbox_job', ['appointment_id'], unique=False, schema='autocare')
    op.create_index('job_due', 'outbox_job', ['due_at'], unique=False, schema='autocare', postgresql_where=sa.text("status IN ('READY','RETRY')"))
    op.create_index('job_lease', 'outbox_job', ['lease_until'], unique=False, schema='autocare', postgresql_where=sa.text("status = 'CLAIMED'"))
    op.create_index('once_per_workflow', 'outbox_job', ['complaint_id', 'workflow_revision', 'kind'], unique=True, schema='autocare', postgresql_where=sa.text("kind IN ('REMIND','CONFIRM')"))



def downgrade():

    op.drop_index('once_per_workflow', table_name='outbox_job', schema='autocare', postgresql_where=sa.text("kind IN ('REMIND','CONFIRM')"))
    op.drop_index('job_lease', table_name='outbox_job', schema='autocare', postgresql_where=sa.text("status = 'CLAIMED'"))
    op.drop_index('job_due', table_name='outbox_job', schema='autocare', postgresql_where=sa.text("status IN ('READY','RETRY')"))
    op.drop_index(op.f('ix_autocare_outbox_job_appointment_id'), table_name='outbox_job', schema='autocare')
    op.drop_table('outbox_job', schema='autocare')
    op.drop_index('one_unreleased_handoff', table_name='handoff', schema='autocare', postgresql_where=sa.text("status <> 'RELEASED'"))
    op.drop_index(op.f('ix_autocare_handoff_complaint_id'), table_name='handoff', schema='autocare')
    op.drop_index('handoff_pending', table_name='handoff', schema='autocare', postgresql_where=sa.text("status = 'PENDING'"))
    op.drop_table('handoff', schema='autocare')
    op.drop_index(op.f('ix_autocare_case_event_receipt_id'), table_name='case_event', schema='autocare')
    op.drop_table('case_event', schema='autocare')
    op.drop_index('one_occupied_slot', table_name='appointment', schema='autocare', postgresql_where=sa.text("status IN ('BOOKED', 'IN_SERVICE')"))
    op.drop_index('one_active_appointment', table_name='appointment', schema='autocare', postgresql_where=sa.text("status IN ('BOOKED', 'IN_SERVICE')"))
    op.drop_index(op.f('ix_autocare_appointment_slot_id'), table_name='appointment', schema='autocare')
    op.drop_index(op.f('ix_autocare_appointment_replaces_id'), table_name='appointment', schema='autocare')
    op.drop_index(op.f('ix_autocare_appointment_complaint_id'), table_name='appointment', schema='autocare')
    op.drop_table('appointment', schema='autocare')
    op.drop_index('one_active_case', table_name='complaint', schema='autocare', postgresql_where=sa.text("state NOT IN ('CLOSED', 'CANCELLED')"))
    op.drop_index(op.f('ix_autocare_complaint_prior_complaint_id'), table_name='complaint', schema='autocare')
    op.drop_index('complaint_vehicle_owner', table_name='complaint', schema='autocare')
    op.drop_index('complaint_contact_state', table_name='complaint', schema='autocare')
    op.drop_table('complaint', schema='autocare')
    op.drop_index(op.f('ix_autocare_vehicle_contact_id'), table_name='vehicle', schema='autocare')
    op.drop_table('vehicle', schema='autocare')
    op.drop_index('slot_start', table_name='slot', schema='autocare')
    op.drop_table('slot', schema='autocare')
    op.drop_table('contact_link', schema='autocare')
    op.drop_table('command_receipt', schema='autocare')
    op.execute(sa.schema.DropSchema('autocare'))
