import uuid
from datetime import datetime
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy.dialects.postgresql import UUID, ENUM as PG_ENUM

db = SQLAlchemy()

class User(db.Model):
    __tablename__ = 'User'
    
    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    name = db.Column(db.String(255), nullable=True)
    email = db.Column(db.String(255), unique=True, nullable=False)
    emailVerified = db.Column(db.DateTime, nullable=True)
    image = db.Column(db.String(255), nullable=True)
    passwordHash = db.Column(db.String(255), nullable=True)
    role = db.Column(PG_ENUM('USER', 'ADMIN', name='UserRole', create_type=False), default="USER")
    createdAt = db.Column(db.DateTime, default=datetime.utcnow)
    updatedAt = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relationships
    memberships = db.relationship('Member', backref='user', cascade="all, delete-orphan")
    folders = db.relationship('Folder', backref='user', cascade="all, delete-orphan")
    chats = db.relationship('Chat', backref='user', cascade="all, delete-orphan")
    apiKeys = db.relationship('ApiKey', backref='user', cascade="all, delete-orphan")
    agents = db.relationship('Agent', backref='user', cascade="all, delete-orphan")
    subscriptions = db.relationship('Subscription', backref='user', cascade="all, delete-orphan")

class Workspace(db.Model):
    __tablename__ = 'Workspace'
    
    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    name = db.Column(db.String(255), nullable=False)
    slug = db.Column(db.String(255), unique=True, nullable=False)
    createdAt = db.Column(db.DateTime, default=datetime.utcnow)
    updatedAt = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relationships
    members = db.relationship('Member', backref='workspace', cascade="all, delete-orphan")
    chats = db.relationship('Chat', backref='workspace', cascade="all, delete-orphan")
    folders = db.relationship('Folder', backref='workspace', cascade="all, delete-orphan")
    apiKeys = db.relationship('ApiKey', backref='workspace', cascade="all, delete-orphan")

class Member(db.Model):
    __tablename__ = 'Member'
    
    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    workspaceId = db.Column(db.String(36), db.ForeignKey('Workspace.id', ondelete='CASCADE'), nullable=False)
    userId = db.Column(db.String(36), db.ForeignKey('User.id', ondelete='CASCADE'), nullable=False)
    role = db.Column(PG_ENUM('OWNER', 'ADMIN', 'MEMBER', name='WorkspaceRole', create_type=False), default="MEMBER")
    createdAt = db.Column(db.DateTime, default=datetime.utcnow)
    updatedAt = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    __table_args__ = (db.UniqueConstraint('workspaceId', 'userId', name='_workspace_user_uc'),)

class Folder(db.Model):
    __tablename__ = 'Folder'
    
    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    name = db.Column(db.String(255), nullable=False)
    workspaceId = db.Column(db.String(36), db.ForeignKey('Workspace.id', ondelete='CASCADE'), nullable=False)
    userId = db.Column(db.String(36), db.ForeignKey('User.id', ondelete='CASCADE'), nullable=False)
    createdAt = db.Column(db.DateTime, default=datetime.utcnow)
    updatedAt = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relationships
    chats = db.relationship('Chat', backref='folder', cascade="all, delete")

class Chat(db.Model):
    __tablename__ = 'Chat'
    
    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    title = db.Column(db.String(255), nullable=False)
    isPinned = db.Column(db.Boolean, default=False)
    isArchived = db.Column(db.Boolean, default=False)
    isShared = db.Column(db.Boolean, default=False)
    folderId = db.Column(db.String(36), db.ForeignKey('Folder.id', ondelete='SET NULL'), nullable=True)
    workspaceId = db.Column(db.String(36), db.ForeignKey('Workspace.id', ondelete='CASCADE'), nullable=False)
    userId = db.Column(db.String(36), db.ForeignKey('User.id', ondelete='CASCADE'), nullable=False)
    agentId = db.Column(db.String(36), db.ForeignKey('Agent.id', ondelete='SET NULL'), nullable=True)
    createdAt = db.Column(db.DateTime, default=datetime.utcnow)
    updatedAt = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relationships
    messages = db.relationship('Message', backref='chat', cascade="all, delete-orphan", order_by="Message.createdAt.asc()")
    attachments = db.relationship('Attachment', backref='chat', cascade="all, delete-orphan")

class Message(db.Model):
    __tablename__ = 'Message'
    
    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    chatId = db.Column(db.String(36), db.ForeignKey('Chat.id', ondelete='CASCADE'), nullable=False)
    role = db.Column(PG_ENUM('USER', 'ASSISTANT', name='MessageRole', create_type=False), nullable=False)  # "USER" or "ASSISTANT"
    content = db.Column(db.Text, nullable=False)
    isLiked = db.Column(db.Boolean, default=False)
    isDisliked = db.Column(db.Boolean, default=False)
    createdAt = db.Column(db.DateTime, default=datetime.utcnow)
    updatedAt = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Relationships
    attachments = db.relationship('Attachment', backref='message', cascade="all, delete-orphan")

class Attachment(db.Model):
    __tablename__ = 'Attachment'
    
    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    name = db.Column(db.String(255), nullable=False)
    size = db.Column(db.Integer, nullable=False)
    type = db.Column(db.String(255), nullable=False)
    url = db.Column(db.String(2048), nullable=False)
    chatId = db.Column(db.String(36), db.ForeignKey('Chat.id', ondelete='CASCADE'), nullable=False)
    messageId = db.Column(db.String(36), db.ForeignKey('Message.id', ondelete='SET NULL'), nullable=True)
    createdAt = db.Column(db.DateTime, default=datetime.utcnow)

class ApiKey(db.Model):
    __tablename__ = 'ApiKey'
    
    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    name = db.Column(db.String(255), nullable=False)
    key = db.Column(db.String(255), unique=True, nullable=False)
    userId = db.Column(db.String(36), db.ForeignKey('User.id', ondelete='CASCADE'), nullable=False)
    workspaceId = db.Column(db.String(36), db.ForeignKey('Workspace.id', ondelete='CASCADE'), nullable=False)
    createdAt = db.Column(db.DateTime, default=datetime.utcnow)
    lastUsedAt = db.Column(db.DateTime, nullable=True)

class Agent(db.Model):
    __tablename__ = 'Agent'
    
    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    name = db.Column(db.String(255), nullable=False)
    description = db.Column(db.Text, nullable=True)
    systemPrompt = db.Column(db.Text, nullable=False)
    avatarUrl = db.Column(db.String(255), nullable=True)
    userId = db.Column(db.String(36), db.ForeignKey('User.id', ondelete='CASCADE'), nullable=False)
    createdAt = db.Column(db.DateTime, default=datetime.utcnow)
    updatedAt = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    chats = db.relationship('Chat', backref='agent', cascade="all, delete")

class Subscription(db.Model):
    __tablename__ = 'Subscription'
    
    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    userId = db.Column(db.String(36), db.ForeignKey('User.id', ondelete='CASCADE'), nullable=False)
    stripeCustomerId = db.Column(db.String(255), nullable=True)
    stripeSubscriptionId = db.Column(db.String(255), unique=True, nullable=True)
    stripePriceId = db.Column(db.String(255), nullable=True)
    status = db.Column(db.String(50), nullable=False)
    currentPeriodEnd = db.Column(db.DateTime, nullable=True)
    createdAt = db.Column(db.DateTime, default=datetime.utcnow)
    updatedAt = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
