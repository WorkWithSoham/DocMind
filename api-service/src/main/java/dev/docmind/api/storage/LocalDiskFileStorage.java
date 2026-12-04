package dev.docmind.api.storage;

import java.io.IOException;
import java.io.InputStream;
import java.net.URI;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.Objects;
import java.util.UUID;
import java.util.regex.Pattern;

/**
 * {@link FileStorage} on a local directory (in Docker, the shared {@code docmind-files}
 * volume). The local stand-in for S3.
 *
 * <p>Writes go to a temporary file in the same directory and are then renamed into place.
 * A rename within one filesystem is atomic, so a crash mid-upload leaves at most a stray
 * temp file, never a half-written file under the final name.
 */
public class LocalDiskFileStorage implements FileStorage {

	private static final Pattern EXTENSION = Pattern.compile("[a-z0-9]{1,10}");

	private static final String TEMP_SUFFIX = ".part";

	private final Path root;

	/**
	 * Creates the root directory if needed, so a missing or unwritable volume fails at
	 * startup rather than on the first upload.
	 */
	public LocalDiskFileStorage(Path root) throws IOException {
		this.root = Files.createDirectories(root).toAbsolutePath().normalize();
	}

	@Override
	public StoredFile store(UUID documentId, String extension, InputStream content) throws IOException {
		Objects.requireNonNull(documentId, "documentId");
		Objects.requireNonNull(content, "content");
		if (extension == null || !EXTENSION.matcher(extension).matches()) {
			throw new IllegalArgumentException("Invalid file extension: " + extension);
		}

		Path target = root.resolve(documentId + "." + extension);
		// Same directory as the target, so the final move is a same-filesystem rename.
		Path temp = Files.createTempFile(root, documentId + "-", TEMP_SUFFIX);
		try {
			long size = Files.copy(content, temp, StandardCopyOption.REPLACE_EXISTING);
			Files.move(temp, target, StandardCopyOption.ATOMIC_MOVE);
			return new StoredFile(target.toUri(), size);
		}
		catch (IOException | RuntimeException e) {
			Files.deleteIfExists(temp);
			throw e;
		}
	}

	@Override
	public void delete(URI uri) throws IOException {
		Files.deleteIfExists(pathInsideRoot(uri));
	}

	/**
	 * Converts a {@code file:} URI back to a path, refusing anything outside the storage root.
	 * URIs come from the database, so this guards against a bad row deleting arbitrary files.
	 */
	private Path pathInsideRoot(URI uri) {
		if (uri == null || !"file".equals(uri.getScheme())) {
			throw new IllegalArgumentException("Not a file: URI: " + uri);
		}
		Path path = Path.of(uri).toAbsolutePath().normalize();
		if (!path.getParent().equals(root)) {
			throw new IllegalArgumentException("URI is outside the storage root: " + uri);
		}
		return path;
	}

}
