package dev.docmind.api.storage;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.UUID;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;

import dev.docmind.api.storage.FileStorage.StoredFile;

/** Plain unit tests: no Spring, no Docker, just a throwaway directory per test. */
class LocalDiskFileStorageTests {

	@TempDir
	Path root;

	LocalDiskFileStorage storage;

	@BeforeEach
	void setUp() throws IOException {
		storage = new LocalDiskFileStorage(root);
	}

	private static InputStream bytes(String s) {
		return new ByteArrayInputStream(s.getBytes(StandardCharsets.UTF_8));
	}

	@Test
	void storesBytesUnderDocumentIdAndReturnsFileUri() throws IOException {
		UUID id = UUID.randomUUID();

		StoredFile stored = storage.store(id, "pdf", bytes("%PDF-1.7 hello"));

		Path expected = root.resolve(id + ".pdf");
		assertThat(stored.uri()).isEqualTo(expected.toUri());
		assertThat(stored.uri().getScheme()).isEqualTo("file");
		assertThat(stored.sizeBytes()).isEqualTo(14);
		assertThat(Files.readString(expected)).isEqualTo("%PDF-1.7 hello");
	}

	@Test
	void leavesNoTempFileAfterSuccess() throws IOException {
		storage.store(UUID.randomUUID(), "pdf", bytes("data"));

		try (var files = Files.list(root)) {
			assertThat(files).noneMatch(p -> p.toString().endsWith(".part"));
		}
	}

	@Test
	void failedWriteLeavesNothingBehind() throws IOException {
		UUID id = UUID.randomUUID();
		// Simulates the client disconnecting halfway through the upload.
		InputStream breaksMidway = new InputStream() {
			int sent = 0;

			@Override
			public int read() throws IOException {
				if (sent++ < 1000) {
					return 'x';
				}
				throw new IOException("connection reset");
			}
		};

		assertThatThrownBy(() -> storage.store(id, "pdf", breaksMidway)).isInstanceOf(IOException.class);

		try (var files = Files.list(root)) {
			assertThat(files).isEmpty();
		}
	}

	@ParameterizedTest
	@ValueSource(strings = { "", "PDF", "../pdf", "pdf/x", "p.df", "averyveryverylongext" })
	void rejectsUnsafeExtensions(String extension) {
		assertThatThrownBy(() -> storage.store(UUID.randomUUID(), extension, bytes("x")))
				.isInstanceOf(IllegalArgumentException.class);
	}

	@Test
	void deleteRemovesFileAndIsIdempotent() throws IOException {
		StoredFile stored = storage.store(UUID.randomUUID(), "pdf", bytes("x"));

		storage.delete(stored.uri());
		storage.delete(stored.uri()); // second call: already gone, no error

		assertThat(Files.exists(Path.of(stored.uri()))).isFalse();
	}

	@Test
	void deleteRefusesPathsOutsideRoot(@TempDir Path elsewhere) throws IOException {
		Path victim = Files.writeString(elsewhere.resolve("keep.txt"), "important");

		assertThatThrownBy(() -> storage.delete(victim.toUri())).isInstanceOf(IllegalArgumentException.class);
		assertThatThrownBy(() -> storage.delete(root.resolve("../" + elsewhere.getFileName() + "/keep.txt").toUri()))
				.isInstanceOf(IllegalArgumentException.class);
		assertThat(victim).exists();
	}

	@Test
	void deleteRefusesNonFileSchemes() {
		assertThatThrownBy(() -> storage.delete(URI.create("s3://bucket/key.pdf")))
				.isInstanceOf(IllegalArgumentException.class);
	}

}
