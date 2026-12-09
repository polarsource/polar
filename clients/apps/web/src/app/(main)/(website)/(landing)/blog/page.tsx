import { StaticImage } from '@/components/Image/StaticImage'
import { ContentPost, getAllContent } from '@/utils/blog'
import { Grid, Text, Heading } from '@polar-sh/orbit'
import { Box } from '@polar-sh/orbit/Box'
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
  <Box
    position="relative"
    overflow="hidden"
    aspectRatio="16 / 9"
    backgroundColor="background-secondary"
  >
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
  </Box>
)

const Meta = ({ post }: { post: ContentPost }) => (
  <Box columnGap="s" alignItems="baseline">
    <Text color="text-secondary">{TYPE_LABEL[post.type]}</Text>
    {post.date ? (
      <>
        <Text color="text-secondary">·</Text>
        <Text color="text-secondary">{formatDate(post.date)}</Text>
      </>
    ) : null}
  </Box>
)

const FeaturedPost = ({ post }: { post: ContentPost }) => (
  <Link href={post.href}>
    <Grid
      templateColumns={{ base: '1fr', lg: 'repeat(2, 1fr)' }}
      gap={{ base: 'xl', lg: 'l' }}
    >
      <Box flexDirection="column" justifyContent="end" rowGap="xl">
        <Box flexDirection="column" rowGap="s" maxWidth="32rem">
          <Heading level={2} size="s" textWrap="pretty">
            {post.title}
          </Heading>
          {post.description ? (
            <Box display="block">
              <Heading
                as="p"
                size="xs"
                color="text-secondary"
                textWrap="pretty"
              >
                {post.description}
              </Heading>
            </Box>
          ) : null}
        </Box>
        <Meta post={post} />
      </Box>
      <Cover post={post} sizes="(min-width: 1024px) 50vw, 100vw" />
    </Grid>
  </Link>
)

const PostCard = ({ post }: { post: ContentPost }) => (
  <Link href={post.href}>
    <Box flexDirection="column" rowGap="l">
      <Cover
        post={post}
        sizes="(min-width: 1280px) 25vw, (min-width: 768px) 50vw, 100vw"
      />
      <Box flexDirection="column" rowGap="xs">
        <Text fontSize={3} as="h3" textWrap="balance">
          {post.title}
        </Text>
        <Meta post={post} />
      </Box>
    </Box>
  </Link>
)

export default function BlogPage() {
  const [featured, ...posts] = getAllContent()

  return (
    <Box width="100%" flexDirection="column">
      <Box
        as="section"
        width="100%"
        flexDirection="column"
        rowGap={{ base: '3xl', md: '4xl' }}
        paddingTop={{ base: 'm', md: '5xl' }}
        paddingBottom={{ base: '3xl', md: '5xl' }}
      >
        <Grid
          templateColumns={{ base: '1fr', lg: 'repeat(2, 1fr)' }}
          gap={{ base: '2xl', lg: 'l' }}
        >
          <Box flexDirection="column">
            <Heading level={1} size="s">
              Blog
            </Heading>
            <Heading as="p" size="s" color="text-secondary" textWrap="balance">
              Thinking out loud
            </Heading>
          </Box>
        </Grid>
        {featured ? <FeaturedPost post={featured} /> : null}
      </Box>

      <Box
        as="section"
        width="100%"
        paddingVertical={{ base: '4xl', md: '5xl' }}
        marginVertical={{ base: 'none', md: '2xl' }}
        borderTopWidth={1}
        borderStyle="solid"
        borderColor="border-primary"
      >
        <Grid
          templateColumns={{
            base: '1fr',
            md: 'repeat(2, 1fr)',
            xl: 'repeat(3, 1fr)',
          }}
          columnGap="l"
          rowGap={{ base: '3xl', xl: '4xl' }}
        >
          {posts.map((post) => (
            <PostCard key={`${post.type}-${post.slug}`} post={post} />
          ))}
        </Grid>
      </Box>
    </Box>
  )
}
