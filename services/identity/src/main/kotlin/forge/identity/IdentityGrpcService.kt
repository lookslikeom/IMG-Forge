// Serve member cards and verification keys, and exchange personal tokens for scoped access.

package forge.identity

import forge.identity.v1.BatchGetMembersRequest
import forge.identity.v1.BatchGetMembersResponse
import forge.identity.v1.GetSigningKeysRequest
import forge.identity.v1.GetSigningKeysResponse
import forge.identity.v1.IdentityServiceGrpc
import forge.identity.v1.ExchangeCredentialRequest
import forge.identity.v1.AccessToken
import io.grpc.Status
import io.grpc.stub.StreamObserver
import org.springframework.context.annotation.Lazy
import org.springframework.stereotype.Service
import java.util.UUID

@Service
class IdentityGrpcService(
    private val members: MemberRepository,
    @Lazy private val signingKeys: SigningKeys,
    @Lazy private val credentials: PersonalTokens
) :
    IdentityServiceGrpc.IdentityServiceImplBase() {

    override fun exchangeCredential(
        request: ExchangeCredentialRequest,
        responseObserver: StreamObserver<AccessToken>
    ) {
        val token = credentials.exchange(request.credential, request.requestedScopesList)
        if (token == null) {
            responseObserver.onError(Status.UNAUTHENTICATED.withDescription("Invalid credential").asRuntimeException())
            return
        }
        responseObserver.onNext(token)
        responseObserver.onCompleted()
    }

    override fun batchGetMembers(
        request: BatchGetMembersRequest,
        responseObserver: StreamObserver<BatchGetMembersResponse>
    ) {
        // Validate every UUID before querying the repository.
        val memberIds = try {
            request.memberIdsList.map { value ->
                UUID.fromString(value).also { uuid ->
                    require(uuid.toString().equals(value, ignoreCase = true))
                }
            }
        } catch (exception: IllegalArgumentException) {
            responseObserver.onError(
                Status.INVALID_ARGUMENT.withDescription("Each member ID must be a valid UUID").asRuntimeException()
            )
            return
        }

        // Return found cards and missing IDs separately so a partial match is useful.
        val response = BatchGetMembersResponse.newBuilder()
        for (id in memberIds) {
            val member = members.findById(id)
            if (member == null) {
                response.addMissingIds(id.toString())
            } else {
                response.addCards(member.toMemberCard())
            }
        }

        responseObserver.onNext(response.build())
        responseObserver.onCompleted()
    }

    override fun getSigningKeys(
        request: GetSigningKeysRequest,
        responseObserver: StreamObserver<GetSigningKeysResponse>
    ) {
        val response = GetSigningKeysResponse.newBuilder()
            .setPublicJwks(signingKeys.publicJwks())
            .build()

        responseObserver.onNext(response)
        responseObserver.onCompleted()
    }

}
