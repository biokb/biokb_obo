from sqlalchemy import ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

prefix = "obo_"


class Base(DeclarativeBase):
    pass


class Ontology(Base):
    __tablename__ = prefix + "ontology"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(255))
    title: Mapped[str | None] = mapped_column(String(500))
    iri: Mapped[str | None] = mapped_column(String(500))
    version: Mapped[str | None] = mapped_column(String(100))
    date: Mapped[str | None] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(Text)
    license: Mapped[str | None] = mapped_column(String(255))

    terms: Mapped[list["Term"]] = relationship(
        back_populates="ontology", cascade="all, delete-orphan", passive_deletes=True
    )


class Term(Base):
    __tablename__ = prefix + "term"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    iri: Mapped[str] = mapped_column(String(255), index=True)
    name: Mapped[str] = mapped_column(String(length=1024))
    definition: Mapped[str | None] = mapped_column(Text)

    ontology_id: Mapped[int] = mapped_column(
        ForeignKey(prefix + "ontology.id", ondelete="CASCADE")
    )

    ontology: Mapped["Ontology"] = relationship(
        back_populates="terms", passive_deletes=True
    )
    synonyms: Mapped[list["Synonym"]] = relationship(
        back_populates="term", cascade="all, delete-orphan", passive_deletes=True
    )
    identifiers: Mapped[list["Identifier"]] = relationship(
        back_populates="term", cascade="all, delete-orphan", passive_deletes=True
    )
    xrefs: Mapped[list["XRef"]] = relationship(
        back_populates="term", cascade="all, delete-orphan", passive_deletes=True
    )
    children_relationships: Mapped[list["ParentChild"]] = relationship(
        foreign_keys="[ParentChild.parent_id]",
        back_populates="parent",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    parent_relationships: Mapped[list["ParentChild"]] = relationship(
        foreign_keys="[ParentChild.child_id]",
        back_populates="child",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    outgoing_relations: Mapped[list["Relation"]] = relationship(
        foreign_keys="[Relation.subject_id]",
        back_populates="subject",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    incoming_relations: Mapped[list["Relation"]] = relationship(
        foreign_keys="[Relation.object_id]",
        back_populates="object",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class ParentChild(Base):
    __tablename__ = prefix + "parent_child"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    parent_id: Mapped[int] = mapped_column(
        ForeignKey(prefix + "term.id", ondelete="CASCADE")
    )
    child_id: Mapped[int] = mapped_column(
        ForeignKey(prefix + "term.id", ondelete="CASCADE")
    )

    parent: Mapped["Term"] = relationship(
        foreign_keys=[parent_id], back_populates="children_relationships"
    )
    child: Mapped["Term"] = relationship(
        foreign_keys=[child_id], back_populates="parent_relationships"
    )


class RelationType(Base):
    __tablename__ = prefix + "relation_type"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    iri: Mapped[str] = mapped_column(String(500), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255))

    relations: Mapped[list["Relation"]] = relationship(
        back_populates="relation_type",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class Relation(Base):
    __tablename__ = prefix + "relation"
    __table_args__ = (
        UniqueConstraint(
            "subject_id",
            "object_id",
            "relation_type_id",
            name="uq_obo_relation_subject_object_type",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    subject_id: Mapped[int] = mapped_column(
        ForeignKey(prefix + "term.id", ondelete="CASCADE")
    )
    object_id: Mapped[int] = mapped_column(
        ForeignKey(prefix + "term.id", ondelete="CASCADE")
    )
    relation_type_id: Mapped[int] = mapped_column(
        ForeignKey(prefix + "relation_type.id", ondelete="CASCADE")
    )

    subject: Mapped["Term"] = relationship(
        foreign_keys=[subject_id], back_populates="outgoing_relations"
    )
    object: Mapped["Term"] = relationship(
        foreign_keys=[object_id], back_populates="incoming_relations"
    )
    relation_type: Mapped["RelationType"] = relationship(back_populates="relations")


class Synonym(Base):
    __tablename__ = prefix + "synonym"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    term_id: Mapped[int] = mapped_column(
        ForeignKey(prefix + "term.id", ondelete="CASCADE")
    )
    synonym: Mapped[str] = mapped_column(Text)
    type: Mapped[str | None] = mapped_column(String(100))
    term: Mapped["Term"] = relationship(back_populates="synonyms")


class Identifier(Base):
    __tablename__ = prefix + "identifier"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    term_id: Mapped[int] = mapped_column(
        ForeignKey(prefix + "term.id", ondelete="CASCADE")
    )
    identifier: Mapped[str] = mapped_column(String(255))

    term: Mapped["Term"] = relationship(back_populates="identifiers")


class XRef(Base):
    __tablename__ = prefix + "xref"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    term_id: Mapped[int] = mapped_column(
        ForeignKey(prefix + "term.id", ondelete="CASCADE")
    )
    database: Mapped[str] = mapped_column(String(100))
    reference_id: Mapped[str] = mapped_column(String(255))
    uri: Mapped[str | None] = mapped_column(String(1000))

    term: Mapped["Term"] = relationship(back_populates="xrefs")
