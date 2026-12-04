package dev.docmind.api.domain;

import java.time.Instant;
import java.util.Objects;
import java.util.UUID;

import org.hibernate.annotations.Generated;
import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.generator.EventType;
import org.hibernate.type.SqlTypes;
import org.springframework.data.domain.Persistable;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.Id;
import jakarta.persistence.PostLoad;
import jakarta.persistence.PostPersist;
import jakarta.persistence.Table;
import jakarta.persistence.Transient;

/**
 * An uploaded file's metadata: one row of {@code documents}.
 *
 * <p>The schema is owned by Flyway (V2__documents.sql); this class only mirrors it,
 * and {@code ddl-auto=validate} fails startup if the two drift apart.
 *
 * <p>The id is generated in Java, not by Postgres, so the upload flow knows it before
 * anything is written: the stored file, the row, the log lines and the
 * {@code document.uploaded} event all share one id from the start.
 */
@Entity
@Table(name = "documents")
public class Document implements Persistable<UUID> {

	@Id
	private UUID id;

	@Column(nullable = false)
	private String filename;

	@Column(name = "content_type", nullable = false)
	private String contentType;

	@Column(name = "size_bytes", nullable = false)
	private long sizeBytes;

	/** Fixed-width hex digest. Mapped as CHAR so Hibernate's validation matches {@code char(64)}. */
	@JdbcTypeCode(SqlTypes.CHAR)
	@Column(nullable = false, length = 64, unique = true)
	private String sha256;

	@Column(name = "storage_uri", nullable = false)
	private String storageUri;

	/** Stored by name ("INDEXED"), never by ordinal, so reordering the enum can't corrupt rows. */
	@Enumerated(EnumType.STRING)
	@Column(nullable = false)
	private DocumentStatus status;

	/** Set by the column DEFAULT; Hibernate never writes it, only reads it back after INSERT. */
	@Generated(event = EventType.INSERT)
	@Column(name = "created_at", nullable = false, insertable = false, updatable = false)
	private Instant createdAt;

	/** Maintained by the set_updated_at trigger, so it is correct whichever service writes the row. */
	@Generated(event = { EventType.INSERT, EventType.UPDATE })
	@Column(name = "updated_at", nullable = false, insertable = false, updatable = false)
	private Instant updatedAt;

	/**
	 * Tells Spring Data whether {@code save()} should INSERT or UPDATE. Because the id is
	 * assigned up front, Spring can't use "id == null" to detect new entities; without
	 * this flag every save of a new document would first run a SELECT to check.
	 */
	@Transient
	private boolean isNew = true;

	/** Required by JPA, which instantiates entities reflectively when loading rows. */
	protected Document() {
	}

	/** Creates a freshly uploaded document in status {@link DocumentStatus#UPLOADED}. */
	public Document(UUID id, String filename, String contentType, long sizeBytes, String sha256,
			String storageUri) {
		this.id = Objects.requireNonNull(id, "id");
		this.filename = Objects.requireNonNull(filename, "filename");
		this.contentType = Objects.requireNonNull(contentType, "contentType");
		this.sizeBytes = sizeBytes;
		this.sha256 = Objects.requireNonNull(sha256, "sha256");
		this.storageUri = Objects.requireNonNull(storageUri, "storageUri");
		this.status = DocumentStatus.UPLOADED;
	}

	@PostPersist
	@PostLoad
	void markNotNew() {
		this.isNew = false;
	}

	@Override
	public boolean isNew() {
		return isNew;
	}

	@Override
	public UUID getId() {
		return id;
	}

	public String getFilename() {
		return filename;
	}

	public String getContentType() {
		return contentType;
	}

	public long getSizeBytes() {
		return sizeBytes;
	}

	public String getSha256() {
		return sha256;
	}

	public String getStorageUri() {
		return storageUri;
	}

	public DocumentStatus getStatus() {
		return status;
	}

	public Instant getCreatedAt() {
		return createdAt;
	}

	public Instant getUpdatedAt() {
		return updatedAt;
	}

	/** Identity is the id alone: it is assigned at construction and never changes. */
	@Override
	public boolean equals(Object o) {
		return this == o || (o instanceof Document other && id.equals(other.id));
	}

	@Override
	public int hashCode() {
		return id.hashCode();
	}

}
