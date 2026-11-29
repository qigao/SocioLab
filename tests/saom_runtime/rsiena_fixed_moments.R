# Independent reference runtime, RSiena 1.5.0. No participant data.
suppressPackageStartupMessages(library(RSiena))
options(digits = 17, warn = 1)
args <- commandArgs(trailingOnly=TRUE)
stopifnot(length(args)==4L, as.character(packageVersion("RSiena"))=="1.5.0")
folder <- normalizePath(args[1], mustWork=TRUE)
waves <- as.integer(args[2])
seed <- as.integer(args[3])
replicates <- as.integer(args[4])
stopifnot(waves %in% c(2L,4L), !is.na(seed), replicates==4096L)
rd <- function(name) as.matrix(read.table(file.path(folder,name),header=FALSE))
behavior <- rd("behavior.tsv")
n <- nrow(behavior)
stopifnot(ncol(behavior)==waves,n %in% c(20L,40L),
          all(is.finite(behavior)),all(behavior %in% 1:5),
          min(behavior)==1,max(behavior)==5)
networks <- array(0,dim=c(n,n,waves))
for (m in seq_len(waves)) {
    matrix <- rd(sprintf("net-%d.tsv",m))
    stopifnot(identical(dim(matrix),c(n,n)),all(matrix %in% 0:1),
              all(diag(matrix)==0))
    networks[,,m] <- matrix
}
stopifnot(any(vapply(seq_len(waves),function(m)
    !isSymmetric(networks[,,m]),logical(1))))
net <- sienaDependent(networks,allowOnly=FALSE)
level <- sienaDependent(behavior,type="behavior",allowOnly=FALSE)
dat <- sienaDataCreate(net,level)
eff <- getEffects(dat)
eff <- includeEffects(eff,transTrip,name="net",verbose=FALSE)
eff <- includeEffects(eff,altX,egoX,simX,name="net",interaction1="level",verbose=FALSE)
eff <- includeEffects(eff,avSim,name="level",interaction1="net",verbose=FALSE)
# Canonical keys use dependent-variable names, not effect row positions.
keys <- function(e) {
    stopifnot(all(e$type %in% c("rate","eval")),!any(e$fix),!any(e$test))
    result <- character(nrow(e))
    for (i in seq_len(nrow(e))) {
        if (e$basicRate[i]) {
            stopifnot(e$name[i] %in% c("net","level"),e$type[i]=="rate",
                      e$period[i] %in% seq_len(waves-1L))
            label <- if (e$name[i]=="net") "net" else "beh"
            result[i] <- sprintf("rate %s (p%d)",label,as.integer(e$period[i]))
        } else {
            stopifnot(e$type[i]=="eval")
            if (e$name[i]=="net") {
                stopifnot(e$shortName[i] %in% c("density","recip","transTrip","altX","egoX","simX"))
                if (e$shortName[i] %in% c("altX","egoX","simX"))
                    stopifnot(e$interaction1[i]=="level")
                result[i] <- e$shortName[i]
            } else {
                stopifnot(e$name[i]=="level",e$shortName[i] %in% c("linear","quad","avSim"))
                if (e$shortName[i]=="avSim") stopifnot(e$interaction1[i]=="net")
                result[i] <- paste("beh",e$shortName[i])
            }
        }
    }
    stopifnot(!anyDuplicated(result))
    result
}
requested <- read.delim(file.path(folder,"parameters.tsv"),check.names=FALSE,stringsAsFactors=FALSE)
stopifnot(identical(names(requested),c("key","theta")),!anyDuplicated(requested$key),
          all(is.finite(requested$theta)),nrow(requested)==2L*(waves-1L)+9L)
sel <- which(eff$include)
before <- keys(eff[sel,,drop=FALSE])
stopifnot(setequal(before,requested$key),length(before)==nrow(requested))
eff$initialValue[sel] <- requested$theta[match(before,requested$key)]
alg <- sienaAlgorithmCreate(projname=NULL,cond=FALSE,simOnly=TRUE,
    useStdInits=FALSE,dolby=FALSE,nsub=0,n3=replicates,seed=seed)
ans <- siena07(alg,data=dat,effects=eff,batch=TRUE,verbose=FALSE,
    silent=TRUE,useCluster=FALSE)
stopifnot(isTRUE(ans$OK),identical(ans$termination,"OK"),ans$Phase3nits==replicates)
after <- keys(ans$requestedEffects)
p <- length(after)
stopifnot(length(after)==length(before),setequal(after,before),
    length(ans$theta)==p,length(ans$targets)==p,
    all(abs(ans$theta-requested$theta[match(after,requested$key)])<1e-12),
    identical(dim(ans$sf),c(replicates,p)),all(is.finite(ans$sf)),
    all(is.finite(ans$targets)))
# sf is Phase-3 deviations, not the original statistics.
moments <- sweep(ans$sf,2,as.numeric(ans$targets),"+")
ord <- match(requested$key,after)
moments <- moments[,ord,drop=FALSE]
result <- data.frame(key=requested$key,theta=ans$theta[ord],
    target=as.numeric(ans$targets)[ord],mean=colMeans(moments),
    sd=apply(moments,2,sd),check.names=FALSE)
write.table(result,file.path(folder,"reference.tsv"),sep="\t",quote=FALSE,row.names=FALSE)
write.table(cov(moments),file.path(folder,"covariance.tsv"),sep="\t",
    quote=FALSE,row.names=FALSE,col.names=FALSE)
write.table(data.frame(key=c("RSiena","R","replicates","seed","behavior_range","similarity_mean"),
    value=c(as.character(packageVersion("RSiena")),as.character(getRversion()),
        as.character(ans$Phase3nits),as.character(seed),
        as.character(attr(dat$depvars$level,"range")),
        format(attr(dat$depvars$level,"simMean"),digits=17,scientific=TRUE))),
    file.path(folder,"metadata.tsv"),sep="\t",quote=FALSE,row.names=FALSE)
cat("RSiena fixed-parameter reference completed:",n,"actors,",waves,"waves,",replicates,"replicates\n")
