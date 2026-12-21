import { StaticImage } from '@/components/Image/StaticImage'
import { ContentPost, getAllContent } from '@/utils/blog'
import { Ground } from '@/components/Landing/home/ground'
import { PageHero } from '@/components/Landing/home/PageHero'
import { Text } from '@polar-sh/orbit'
import Link from 'next/link'

function formatDate(dateStr: string) {
  if (!dateStr) return null
  return new Date(dateStr).toLocaleDateString('en-US', {
    year: 'numeric',
    month: 'long',
    day: 'numeric',
  })
}

const TYPE_LABEL: Record<ContentPost['type'], string> = {
  blog: 'Blog',
  story: 'Customer story',
}

const Cover = ({ post, sizes }: { post: ContentPost; sizes: string }) => (
  <div className="relative aspect-video overflow-hidden rounded-lg bg-[#ececec]">
    {post.image ? (
      <StaticImage
        src={post.image}
        alt={post.title}
        fill
        className="object-cover"
        sizes={sizes}
        unoptimized
      />
    ) : null}
  </div>
)

const Meta = ({ post }: { post: ContentPost }) => (
  <span className="flex items-baseline gap-2 whitespace-nowrap">
    <Text color="muted">{TYPE_LABEL[post.type]}</Text>
    {post.date ? (
      <>
        <Text color="muted">·</Text>
        <Text color="muted">{formatDate(post.date)}</Text>
      </>
    ) : null}
  </span>
)

const FeaturedPost = ({ post }: { post: ContentPost }) => (
  <Link href={post.href} className="flex flex-col gap-6 text-left">
    <Cover post={post} sizes="(min-width: 1280px) 1280px, 100vw" />
    <div className="flex flex-col gap-3 md:flex-row md:items-baseline md:justify-between md:gap-12">
      <div className="flex max-w-2xl flex-col gap-1">
        <Text variant="heading-xs" as="h2" color="inherit" wrap="pretty">
          {post.title}
        </Text>
        {post.description ? (
          <Text variant="body" as="p" color="muted" wrap="pretty">
            {post.description}
          </Text>
        ) : null}
      </div>
      <Meta post={post} />
    </div>
  </Link>
)

const PostCard = ({ post }: { post: ContentPost }) => (
  <Link href={post.href} className="flex flex-col gap-4">
    <Cover
      post={post}
      sizes="(min-width: 1280px) 25vw, (min-width: 768px) 50vw, 100vw"
    />
    <div className="flex flex-col gap-1">
      <Text variant="body" as="h3" color="inherit" wrap="balance">
        {post.title}
      </Text>
      <Meta post={post} />
    </div>
  </Link>
)

export default function BlogPage() {
  const [featured, ...posts] = getAllContent()

  return (
    <article className="flex w-full flex-col font-[430] [&_:is(h2,h3,p,span)]:font-[430]!">
      <PageHero lead="Blog." title="Thinking out loud.">
        {featured ? <FeaturedPost post={featured} /> : null}
      </PageHero>
      <Ground>
        <div className="grid gap-x-3 gap-y-12 md:grid-cols-2 xl:grid-cols-3">
          {posts.map((post) => (
            <PostCard key={`${post.type}-${post.slug}`} post={post} />
          ))}
        </div>
      </Ground>
    </article>
  )
}
