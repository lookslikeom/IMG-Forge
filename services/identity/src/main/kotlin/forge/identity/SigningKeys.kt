// Loads Identity’s private signing key and prepares the public key set that other services use for verification.

package forge.identity

import com.nimbusds.jose.JWSAlgorithm
import com.nimbusds.jose.jwk.JWKSet
import com.nimbusds.jose.jwk.KeyUse
import com.nimbusds.jose.jwk.RSAKey
import com.nimbusds.jose.jwk.source.ImmutableJWKSet
import com.nimbusds.jose.proc.SecurityContext
import org.springframework.beans.factory.annotation.Value
import org.springframework.context.annotation.Lazy
import org.springframework.security.oauth2.jwt.JwtEncoder
import org.springframework.security.oauth2.jwt.NimbusJwtEncoder
import org.springframework.stereotype.Component
import java.nio.file.Files
import java.nio.file.Path
import java.security.KeyFactory
import java.security.MessageDigest
import java.security.interfaces.RSAPrivateCrtKey
import java.security.interfaces.RSAPublicKey
import java.security.spec.PKCS8EncodedKeySpec
import java.security.spec.RSAPublicKeySpec
import java.util.Base64

@Component
@Lazy
class SigningKeys(@Value("\${forge.jwt.private-key-path}") privateKeyPath: String) {
    private val keyFactory = KeyFactory.getInstance("RSA")
    private val privateKey = loadPrivateKey(Path.of(privateKeyPath))
    val publicKey = keyFactory.generatePublic(
        RSAPublicKeySpec(privateKey.modulus, privateKey.publicExponent)
    ) as RSAPublicKey

    val keyId: String = Base64.getUrlEncoder().withoutPadding().encodeToString(
        MessageDigest.getInstance("SHA-256").digest(publicKey.encoded)
    )

    fun encoder(): JwtEncoder {
        val signingKey = RSAKey.Builder(publicKey)
            .privateKey(privateKey)
            .keyID(keyId)
            .algorithm(JWSAlgorithm.RS256)
            .build()

        return NimbusJwtEncoder(ImmutableJWKSet<SecurityContext>(JWKSet(signingKey)))
    }

    // Expose the public verification key and its ID without including private key material.
    fun publicJwks(): String {
        val verificationKey = RSAKey.Builder(publicKey)
            .keyID(keyId)
            .algorithm(JWSAlgorithm.RS256)
            .keyUse(KeyUse.SIGNATURE)
            .build()

        return JWKSet(verificationKey).toString()
    }

    private fun loadPrivateKey(path: Path): RSAPrivateCrtKey {
        val pem = Files.readString(path)
            .replace("-----BEGIN PRIVATE KEY-----", "")
            .replace("-----END PRIVATE KEY-----", "")
            .filterNot { it.isWhitespace() }

        val key = keyFactory.generatePrivate(
            PKCS8EncodedKeySpec(Base64.getDecoder().decode(pem))
        ) as RSAPrivateCrtKey
        require(key.modulus.bitLength() >= 2048) { "RSA signing keys must be at least 2048 bits" }
        return key
    }
}
