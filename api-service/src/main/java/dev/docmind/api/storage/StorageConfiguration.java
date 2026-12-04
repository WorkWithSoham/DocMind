package dev.docmind.api.storage;

import java.io.IOException;
import java.nio.file.Path;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

/**
 * Chooses the {@link FileStorage} implementation. Only local disk exists today; an S3
 * adapter would be selected here by config, with no change to the code that uploads.
 */
@Configuration(proxyBeanMethods = false)
class StorageConfiguration {

	@Bean
	FileStorage fileStorage(@Value("${docmind.storage.local-root}") Path root) throws IOException {
		return new LocalDiskFileStorage(root);
	}

}
