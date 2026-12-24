// Converts a member into the shared profile card used by gRPC and RabbitMQ.

package forge.identity

import forge.identity.v1.MemberCard
import forge.identity.v1.MemberKind as ProtoMemberKind
import forge.identity.v1.MemberStatus as ProtoMemberStatus

fun Member.toMemberCard(): MemberCard = MemberCard.newBuilder()
    .setMemberId(id.toString())
    .setHandle(handle)
    .setDisplayName(displayName)
    .setAvatarUrl(avatarUrl)
    .setKind(ProtoMemberKind.valueOf("MEMBER_KIND_${kind.name}"))
    .setStatus(ProtoMemberStatus.valueOf("MEMBER_STATUS_${status.name}"))
    .setVersion(version)
    .build()
